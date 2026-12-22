"""
Focused unit tests for the Enterprise Agentic RAG Engine (`rag_engine.py`).

Covers:
1. Loading and section-chunking Markdown playbooks from `knowledge_base/`.
2. BM25 retrieval accuracy for covered destinations (Japan, Paris, Dubai).
3. Agentic relevance grading: KB-Grounded mode skips web fallback when KB matches strongly.
4. Autonomous web fallback: triggers rewritten web search for uncovered destinations (e.g., Antarctica).
5. Citation formatting and retrieval telemetry header in Markdown output.
"""

# ── Imports ───────────────────────────────────────────────────────────────────
from types import SimpleNamespace

import rag_engine


class _FakeLLM:
    """Minimal stub LLM returning deterministic grounded Markdown for unit tests."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def invoke(self, messages):
        self.prompts.append(messages[-1].content)
        return SimpleNamespace(content="### Advisory\n- Follow grounded visa & transit rules.")


# ── Test 1: Knowledge Base Chunking & BM25 Retrieval ──────────────────────────
def test_bm25_retrieval():
    """Verify `knowledge_base/*.md` loads cleanly and ranks relevant sections first."""
    kb = rag_engine.BM25KnowledgeBase()
    assert len(kb.chunks) >= 8, f"Expected >=8 KB chunks, got {len(kb.chunks)}"

    japan_hits = kb.retrieve("Japan Tokyo visa Suica JR pass", top_k=3)
    assert japan_hits, "Expected BM25 hits for Japan query"
    assert any("Japan" in h.chunk.section for h in japan_hits)


# ── Test 2: KB-Grounded Path (No Web Fallback Needed) ─────────────────────────
def test_agentic_rag_kb_grounded():
    """Strong KB match should stay `KB-Grounded` and NOT invoke the web fallback."""
    web_called = {"count": 0}

    def _web_search(q: str) -> str:
        web_called["count"] += 1
        return "Live web result"

    fake_llm = _FakeLLM()
    res = rag_engine.run_agentic_rag(
        user_query="7-day Japan trip under 2 lakhs",
        destination="Japan",
        llm=fake_llm,
        web_search_fn=_web_search,
    )
    assert res.mode == "KB-Grounded"
    assert not res.used_web_fallback
    assert web_called["count"] == 0
    assert res.top_score >= 1.6
    assert "**Retrieval Mode:** `KB-Grounded`" in res.markdown
    assert len(res.citations) >= 1


# ── Test 3: Autonomous Web Fallback Path (Uncovered Destination) ──────────────
def test_agentic_rag_web_fallback():
    """Uncovered destination should autonomously trigger the rewritten web fallback."""
    web_queries: list[str] = []

    def _web_search(q: str) -> str:
        web_queries.append(q)
        return "Antarctica expedition permit & IAATO guidelines."

    fake_llm = _FakeLLM()
    res = rag_engine.run_agentic_rag(
        user_query="10-day Antarctica cruise expedition",
        destination="Antarctica",
        llm=fake_llm,
        web_search_fn=_web_search,
    )
    assert res.used_web_fallback
    assert res.mode in ("Hybrid KB + Web Fallback", "Web-Only Fallback")
    assert len(web_queries) == 1 and "Antarctica" in web_queries[0]
    assert "Live Web (Tavily MCP)" in res.citations
    assert "Antarctica expedition permit" in fake_llm.prompts[0]


# ── Test 4: Shared Retrieval Layer (`retrieve_grounded_context`) ──────────────
def test_retrieve_grounded_context_layer():
    """Verify domain agents can retrieve grounded KB/web context directly without a RAG agent node."""
    ctx_jp = rag_engine.retrieve_grounded_context("5-day Japan trip", "Japan")
    assert ctx_jp.mode == "KB-Grounded"
    assert ctx_jp.chunks_used >= 1
    assert not ctx_jp.used_web_fallback
    assert "Japan" in ctx_jp.kb_context

    ctx_ant = rag_engine.retrieve_grounded_context(
        "Antarctica trip", "Antarctica", web_search_fn=lambda q: "IAATO permit required."
    )
    assert ctx_ant.used_web_fallback
    assert "IAATO permit required." in ctx_ant.web_context
    assert "Live Web (Tavily MCP)" in ctx_ant.citations


# ── Script Entrypoint ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_bm25_retrieval()
    test_agentic_rag_kb_grounded()
    test_agentic_rag_web_fallback()
    test_retrieve_grounded_context_layer()
    print("ALL_AGENTIC_RAG_TESTS_PASSED")
