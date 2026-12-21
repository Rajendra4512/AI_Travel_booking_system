"""
Dual-Mode Agent Execution Adapter (`local` vs `agentcore`).

Decouples `frontend.py` from where the 5-agent LangGraph pipeline executes:
- `EXECUTION_MODE=local` (default on `http://localhost:6041`):
    Runs `main.app.stream(...)` directly in-process with local PostgreSQL and MCP servers.
- `EXECUTION_MODE=agentcore` (AWS deployment):
    Invokes an AWS Bedrock AgentCore Runtime via `boto3` (`bedrock-agentcore`)
    and normalizes the response back into the exact same `{node_name: state_update}`
    chunk stream expected by `frontend.py`.
"""

# ── Standard Library & Third-Party Imports ────────────────────────────────────
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from typing import Any, Iterator

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

load_dotenv(override=True)

# Ordered mapping from AgentCore aggregated JSON keys to LangGraph node names
_AGGREGATED_NODE_MAP: tuple[tuple[str, str], ...] = (
    ("rag_agent", "rag_results"),
    ("flight_agent", "flight_results"),
    ("hotel_agent", "hotel_results"),
    ("weather_agent", "weather_results"),
    ("sightseeing_agent", "sightseeing_results"),
    ("itinerary_agent", "itinerary"),
)


# ── Mode Detection Helpers ────────────────────────────────────────────────────
def get_execution_mode() -> str:
    """Return normalized execution mode: `'agentcore'` or `'local'` (default)."""
    raw = (os.getenv("EXECUTION_MODE") or "local").strip().lower()
    return "agentcore" if raw == "agentcore" else "local"


def get_runtime_label() -> str:
    """Return a human-readable sidebar label describing the active agent runtime."""
    if get_execution_mode() == "agentcore":
        return "☁️ AWS Bedrock AgentCore"
    return "💻 Local LangGraph"


# ── AgentCore Session ID & Payload Normalization ──────────────────────────────
def _normalize_session_id(thread_id: str) -> str:
    """
    Build a deterministic AgentCore `runtimeSessionId` (minimum 33 chars, safe charset).

    Bedrock AgentCore enforces a minimum session ID length of 33 characters.
    """
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", (thread_id or "default_user").strip())
    digest = hashlib.sha256(safe.encode("utf-8")).hexdigest()[:24]
    session_id = f"travel-{safe}-{digest}"
    if len(session_id) < 33:
        session_id = session_id.ljust(33, "0")
    return session_id[:128]


def _parse_agentcore_bytes(raw_bytes: bytes) -> Iterator[dict[str, dict[str, Any]]]:
    """
    Parse an AgentCore Runtime response body into LangGraph-compatible update chunks.

    Supports both:
    1. NDJSON / SSE lines of `{"node": "<name>", "update": {...}}`
    2. A single JSON object containing aggregated agent results (`flight_results`, etc.)
    """
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return

    # Case 1: Try parsing as a single JSON object first
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        obj = None

    if isinstance(obj, dict):
        if "node" in obj and "update" in obj:
            yield {str(obj["node"]): dict(obj["update"])}
            return

        llm_calls = int(obj.get("llm_calls", 0) or 0)
        for node_name, field_name in _AGGREGATED_NODE_MAP:
            if field_name in obj:
                update: dict[str, Any] = {field_name: obj[field_name]}
                if node_name == "itinerary_agent":
                    update["llm_calls"] = llm_calls
                yield {node_name: update}
        return

    # Case 2: Line-delimited JSON (NDJSON) or Server-Sent Events (`data: {...}`)
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and "node" in event and "update" in event:
            yield {str(event["node"]): dict(event["update"])}


# ── Local In-Process Execution Path ───────────────────────────────────────────
def _stream_local(user_query: str, thread_id: str) -> Iterator[dict[str, dict[str, Any]]]:
    """Stream updates directly from the local compiled LangGraph `main.app`."""
    # Lazy import keeps AWS-only frontend deployments decoupled from local MCP startup
    from main import app as local_langgraph_app

    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "messages": [HumanMessage(content=user_query)],
        "user_query": user_query,
        "rag_results": "",
        "flight_results": "",
        "hotel_results": "",
        "weather_results": "",
        "sightseeing_results": "",
        "itinerary": "",
        "llm_calls": 0,
    }
    yield from local_langgraph_app.stream(
        initial_state,
        config=config,
        stream_mode="updates",
    )


# ── AWS Bedrock AgentCore Remote Execution Path ───────────────────────────────
def _stream_agentcore(
    user_query: str,
    thread_id: str,
    boto_client: Any | None = None,
) -> Iterator[dict[str, dict[str, Any]]]:
    """Invoke AWS Bedrock AgentCore Runtime and yield normalized LangGraph-style chunks."""
    runtime_arn = (os.getenv("AGENTCORE_RUNTIME_ARN") or "").strip()
    if not runtime_arn:
        raise RuntimeError(
            "EXECUTION_MODE is set to 'agentcore', but AGENTCORE_RUNTIME_ARN is not configured."
        )

    region = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
        or "ap-southeast-2"
    ).strip()

    if boto_client is None:
        import boto3
        from botocore.config import Config

        # 5-agent LangGraph + MCP runs can take 60-120s; raise read_timeout and disable
        # automatic retries so boto3 never double-invokes the AgentCore Runtime.
        boto_client = boto3.client(
            "bedrock-agentcore",
            region_name=region,
            config=Config(
                read_timeout=300,
                connect_timeout=15,
                retries={"max_attempts": 1},
            ),
        )

    payload_bytes = json.dumps(
        {
            "user_query": user_query,
            "thread_id": thread_id,
        }
    ).encode("utf-8")

    # Append a per-run nonce to runtimeSessionId so Bedrock AgentCore always routes
    # to the latest liveVersion instead of sticking to an older warm microVM across deploys.
    runtime_session_id = f"{_normalize_session_id(thread_id)}-{uuid.uuid4().hex[:8]}"[:128]

    response = boto_client.invoke_agent_runtime(
        agentRuntimeArn=runtime_arn,
        runtimeSessionId=runtime_session_id,
        payload=payload_bytes,
    )

    body = response.get("response")
    if body is None:
        return

    # Handle StreamingBody (`.read()`), raw bytes/str, or iterable chunks
    if hasattr(body, "read"):
        raw_bytes = body.read()
        if isinstance(raw_bytes, str):
            raw_bytes = raw_bytes.encode("utf-8")
        yield from _parse_agentcore_bytes(raw_bytes)
    elif isinstance(body, (bytes, bytearray)):
        yield from _parse_agentcore_bytes(bytes(body))
    elif isinstance(body, str):
        yield from _parse_agentcore_bytes(body.encode("utf-8"))
    else:
        for chunk in body:
            if isinstance(chunk, (bytes, bytearray)):
                yield from _parse_agentcore_bytes(bytes(chunk))
            elif isinstance(chunk, str):
                yield from _parse_agentcore_bytes(chunk.encode("utf-8"))


# ── Unified Public Entrypoint ─────────────────────────────────────────────────
def stream_travel_plan(
    user_query: str,
    thread_id: str,
    boto_client: Any | None = None,
) -> Iterator[dict[str, dict[str, Any]]]:
    """
    Stream 5-agent travel plan updates using the configured execution mode.

    - `EXECUTION_MODE=local`     -> runs local `main.app.stream()`
    - `EXECUTION_MODE=agentcore` -> invokes AWS Bedrock AgentCore Runtime
    """
    if get_execution_mode() == "agentcore":
        yield from _stream_agentcore(user_query, thread_id, boto_client=boto_client)
    else:
        yield from _stream_local(user_query, thread_id)
