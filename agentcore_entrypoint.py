"""
AWS Bedrock AgentCore Runtime Entrypoint for the 5-Agent LangGraph Travel Planner.

Wraps `main.app` inside `BedrockAgentCoreApp` so the exact same LangGraph + MCP
pipeline that runs locally can be deployed as a scale-to-zero Bedrock AgentCore
Runtime container (listening on port 8080 via `aws/Dockerfile.agentcore`).

Request payload JSON:
    {"user_query": "5-day Paris trip", "thread_id": "rajendra_user"}

Response payload JSON:
    {
        "flight_results": "...",
        "hotel_results": "...",
        "weather_results": "...",
        "sightseeing_results": "...",
        "itinerary": "...",
        "llm_calls": 4
    }
"""

# ── Standard Library & LangChain Imports ──────────────────────────────────────
from __future__ import annotations

import uuid
from typing import Any

from langchain_core.messages import HumanMessage


# ── Core Request Handler (Framework-Agnostic & Unit-Testable) ─────────────────
def handle_travel_request(
    payload: dict[str, Any],
    graph_app: Any | None = None,
) -> dict[str, Any]:
    """
    Execute the 5-agent LangGraph pipeline for an AgentCore invocation payload.

    Accepts `user_query` (or `prompt`) and an optional `thread_id` for memory isolation,
    then returns a JSON-serializable dictionary of all 5 agent outputs.
    """
    user_query = str(
        payload.get("user_query") or payload.get("prompt") or ""
    ).strip()
    if not user_query:
        return {"error": "Missing required 'user_query' in request payload."}

    thread_id = str(payload.get("thread_id") or uuid.uuid4()).strip()

    if graph_app is None:
        from main import app as compiled_graph

        graph_app = compiled_graph

    result = graph_app.invoke(
        {
            "messages": [HumanMessage(content=user_query)],
            "user_query": user_query,
            "rag_results": "",
            "flight_results": "",
            "hotel_results": "",
            "weather_results": "",
            "sightseeing_results": "",
            "itinerary": "",
            "llm_calls": 0,
        },
        config={"configurable": {"thread_id": thread_id}},
    )

    return {
        "thread_id": thread_id,
        "rag_results": result.get("rag_results", ""),
        "flight_results": result.get("flight_results", ""),
        "hotel_results": result.get("hotel_results", ""),
        "weather_results": result.get("weather_results", ""),
        "sightseeing_results": result.get("sightseeing_results", ""),
        "itinerary": result.get("itinerary", ""),
        "llm_calls": int(result.get("llm_calls", 0) or 0),
    }


# ── Bedrock AgentCore Runtime Binding ─────────────────────────────────────────
try:
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    agentcore_app = BedrockAgentCoreApp()

    @agentcore_app.entrypoint
    def invoke(payload: dict[str, Any]) -> dict[str, Any]:
        """Bedrock AgentCore HTTP entrypoint invoked by `InvokeAgentRuntime`."""
        return handle_travel_request(payload)

except ImportError:
    # Allows local development & unit testing without installing bedrock-agentcore
    agentcore_app = None


# ── Container Entrypoint (Port 8080 for Bedrock AgentCore Runtime) ────────────
if __name__ == "__main__":
    if agentcore_app is None:
        raise RuntimeError(
            "The 'bedrock-agentcore' package is required to run the AgentCore Runtime server. "
            "Install it via `pip install bedrock-agentcore` or build with `aws/Dockerfile.agentcore`."
        )
    agentcore_app.run()
