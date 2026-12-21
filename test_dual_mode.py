"""
Focused unit tests for Dual-Mode Execution (`agent_runner.py` & `agentcore_entrypoint.py`).

Covers:
1. Execution mode detection (`local` default vs `agentcore`).
2. Bedrock AgentCore `runtimeSessionId` normalization (>= 33 chars, safe charset).
3. AgentCore aggregated JSON response parsing into 5 LangGraph node chunks.
4. AgentCore NDJSON / SSE streaming response parsing.
5. Missing `AGENTCORE_RUNTIME_ARN` error handling.
6. `agentcore_entrypoint.handle_travel_request()` with a mock LangGraph app.
"""

# ── Standard Library Imports ──────────────────────────────────────────────────
import io
import json
import os

import agent_runner
import agentcore_entrypoint


# ── Test 1: Mode Detection & Labels ───────────────────────────────────────────
def test_mode_detection():
    """Verify `EXECUTION_MODE` defaults to `local` and switches cleanly to `agentcore`."""
    prev = os.environ.get("EXECUTION_MODE")
    try:
        os.environ.pop("EXECUTION_MODE", None)
        assert agent_runner.get_execution_mode() == "local"
        assert "Local" in agent_runner.get_runtime_label()

        os.environ["EXECUTION_MODE"] = "agentcore"
        assert agent_runner.get_execution_mode() == "agentcore"
        assert "AgentCore" in agent_runner.get_runtime_label()
    finally:
        if prev is None:
            os.environ.pop("EXECUTION_MODE", None)
        else:
            os.environ["EXECUTION_MODE"] = prev


# ── Test 2: AgentCore Session ID Normalization ────────────────────────────────
def test_session_id_normalization():
    """Verify short or special-char thread IDs normalize to >=33 safe characters."""
    sid = agent_runner._normalize_session_id("rajendra_user@test!")
    assert len(sid) >= 33
    assert "@" not in sid and "!" not in sid
    assert sid == agent_runner._normalize_session_id("rajendra_user@test!")


# ── Test 3: AgentCore Remote Invocation (Aggregated JSON + NDJSON) ────────────
def test_agentcore_invocation_paths():
    """Verify `stream_travel_plan` invokes boto3 client and normalizes both JSON & NDJSON bodies."""
    prev_mode = os.environ.get("EXECUTION_MODE")
    prev_arn = os.environ.get("AGENTCORE_RUNTIME_ARN")
    try:
        os.environ["EXECUTION_MODE"] = "agentcore"
        os.environ.pop("AGENTCORE_RUNTIME_ARN", None)

        # Missing ARN should raise a clear RuntimeError
        try:
            list(agent_runner.stream_travel_plan("Paris 3 days", "rajendra_user"))
            raise AssertionError("Expected RuntimeError when AGENTCORE_RUNTIME_ARN is unset")
        except RuntimeError:
            pass

        os.environ["AGENTCORE_RUNTIME_ARN"] = "arn:aws:bedrock-agentcore:ap-southeast-2:123456789012:runtime/test"

        # Case A: Aggregated JSON response
        aggregated_payload = json.dumps(
            {
                "rag_results": "RAG OK",
                "flight_results": "Flights OK",
                "hotel_results": "Hotels OK",
                "weather_results": "Weather OK",
                "sightseeing_results": "Sightseeing OK",
                "itinerary": "Itinerary OK",
                "llm_calls": 5,
            }
        ).encode("utf-8")

        class _FakeBotoClient:
            def __init__(self, body_bytes: bytes):
                self._body = body_bytes
                self.calls = []

            def invoke_agent_runtime(self, **kwargs):
                self.calls.append(kwargs)
                return {"response": io.BytesIO(self._body)}

        fake_client = _FakeBotoClient(aggregated_payload)
        chunks = list(agent_runner.stream_travel_plan("Paris 3 days", "rajendra_user", boto_client=fake_client))
        assert len(fake_client.calls) == 1
        assert len(fake_client.calls[0]["runtimeSessionId"]) >= 33
        assert [list(c.keys())[0] for c in chunks] == [
            "rag_agent",
            "flight_agent",
            "hotel_agent",
            "weather_agent",
            "sightseeing_agent",
            "itinerary_agent",
        ]
        assert chunks[-1]["itinerary_agent"]["llm_calls"] == 5

        # Case B: NDJSON / SSE streaming response
        ndjson_payload = (
            'data: {"node": "flight_agent", "update": {"flight_results": "Stream Flight"}}\n'
            'data: {"node": "itinerary_agent", "update": {"itinerary": "Stream Plan", "llm_calls": 3}}\n'
        ).encode("utf-8")
        stream_client = _FakeBotoClient(ndjson_payload)
        s_chunks = list(agent_runner.stream_travel_plan("Tokyo 5 days", "rajendra_user", boto_client=stream_client))
        assert len(s_chunks) == 2
        assert s_chunks[0]["flight_agent"]["flight_results"] == "Stream Flight"
        assert s_chunks[1]["itinerary_agent"]["itinerary"] == "Stream Plan"
    finally:
        if prev_mode is None:
            os.environ.pop("EXECUTION_MODE", None)
        else:
            os.environ["EXECUTION_MODE"] = prev_mode
        if prev_arn is None:
            os.environ.pop("AGENTCORE_RUNTIME_ARN", None)
        else:
            os.environ["AGENTCORE_RUNTIME_ARN"] = prev_arn


# ── Test 4: AgentCore Entrypoint Handler ──────────────────────────────────────
def test_agentcore_entrypoint_handler():
    """Verify `handle_travel_request` invokes the LangGraph app and returns all 5 outputs."""
    class _FakeGraph:
        def invoke(self, state, config):
            return {
                "rag_results": f"RAG for {state['user_query']}",
                "flight_results": f"Flights for {state['user_query']}",
                "hotel_results": "Hotels",
                "weather_results": "Weather",
                "sightseeing_results": "Sightseeing",
                "itinerary": "Full Itinerary",
                "llm_calls": 5,
            }

    err = agentcore_entrypoint.handle_travel_request({}, graph_app=_FakeGraph())
    assert "error" in err

    res = agentcore_entrypoint.handle_travel_request(
        {"user_query": "Rome 4 days", "thread_id": "rajendra_user"},
        graph_app=_FakeGraph(),
    )
    assert res["thread_id"] == "rajendra_user"
    assert res["rag_results"] == "RAG for Rome 4 days"
    assert res["flight_results"] == "Flights for Rome 4 days"
    assert res["sightseeing_results"] == "Sightseeing"
    assert res["itinerary"] == "Full Itinerary"
    assert res["llm_calls"] == 5


# ── Script Entrypoint ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_mode_detection()
    test_session_id_normalization()
    test_agentcore_invocation_paths()
    test_agentcore_entrypoint_handler()
    print("ALL_DUAL_MODE_TESTS_PASSED")
