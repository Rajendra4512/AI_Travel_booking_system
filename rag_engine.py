"""
Enterprise Agentic RAG Engine (BM25 Local Knowledge Base + Autonomous Web Fallback).

Architecture:
    1. Ingestion & Section-Aware Chunking:
       Loads curated Markdown playbooks from `knowledge_base/*.md` and splits each
       document along `## ` section boundaries into `DocumentChunk` records.
    2. Pure-Python BM25 Retrieval:
       Computes Okapi BM25 relevance scores with zero heavy ML/PyTorch runtime bloat,
       guaranteeing identical fast execution in both local Docker (x86) and AWS
       Bedrock AgentCore Runtime (ARM64).
    3. Agentic Relevance Grading & Autonomous Fallback:
       - Evaluates retrieved chunk scores against `min_relevance_score`.
       - If coverage is strong (`KB-Grounded`), synthesizes travel advisories directly
         from verified KB chunks with inline `[Source: file#section]` citations.
       - If coverage is weak (`Hybrid KB + Web Fallback`), rewrites a targeted travel
         advisory query and invokes the live web-search callback (Tavily MCP) to fill
         gaps before synthesizing grounded guidance.
"""

# ── Standard Library & Typing Imports ─────────────────────────────────────────
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from langchain_core.messages import HumanMessage, SystemMessage

# Default path to curated Markdown playbooks bundled in both local & AgentCore images
DEFAULT_KB_DIR = Path(__file__).resolve().parent / "knowledge_base"

# Common English stopwords excluded from BM25 scoring to improve signal-to-noise ratio
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
        "have", "in", "is", "it", "of", "on", "or", "that", "the", "to", "was",
        "were", "will", "with", "my", "me", "plan", "trip", "days", "day",
    }
)


# ── Data Structures ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class DocumentChunk:
    """Single section-level Markdown chunk indexed by the BM25 retriever."""

    doc_id: str
    source: str
    section: str
    content: str
    tokens: tuple[str, ...]


@dataclass(frozen=True)
class RetrievalHit:
    """Scored retrieval result pairing a `DocumentChunk` with its BM25 score."""

    chunk: DocumentChunk
    score: float


@dataclass(frozen=True)
class RAGContext:
    """Grounded retrieval bundle returned by `retrieve_grounded_context()` for domain agents."""

    mode: str  # "KB-Grounded" | "Hybrid KB + Web Fallback" | "Web-Only Fallback"
    top_score: float
    chunks_used: int
    citations: list[str]
    kb_context: str
    web_context: str
    used_web_fallback: bool


@dataclass(frozen=True)
class AgenticRAGResult:
    """Structured synthesized output returned by `run_agentic_rag()`."""

    mode: str  # "KB-Grounded" | "Hybrid KB + Web Fallback" | "Web-Only Fallback"
    top_score: float
    citations: list[str]
    markdown: str
    used_web_fallback: bool


# ── Tokenization & Markdown Section Chunker ───────────────────────────────────
def _tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer that filters out short/stopword tokens."""
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) > 1 and w not in _STOPWORDS]


def _chunk_markdown_file(path: Path) -> list[DocumentChunk]:
    """Split a Markdown file by level-2 (`## `) headings into section chunks."""
    raw = path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^##\s+", raw)
    chunks: list[DocumentChunk] = []

    for idx, block in enumerate(sections):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        if idx == 0 and lines[0].startswith("#"):
            # Skip top-level file title banner when it has no body bullets
            if len(lines) <= 1:
                continue
            section_title = lines[0].lstrip("#").strip()
            body = "\n".join(lines[1:]).strip()
        else:
            section_title = lines[0].strip()
            body = "\n".join(lines[1:]).strip()

        if not body:
            continue

        # Index both section title (weighted twice) and body text for strong destination recall
        tokens = tuple(_tokenize(f"{section_title} {section_title} {body}"))
        chunks.append(
            DocumentChunk(
                doc_id=f"{path.name}#{section_title}",
                source=path.name,
                section=section_title,
                content=body,
                tokens=tokens,
            )
        )
    return chunks


# ── Pure-Python Okapi BM25 Retriever ──────────────────────────────────────────
class BM25KnowledgeBase:
    """Lightweight Okapi BM25 retriever over local Markdown travel playbooks."""

    def __init__(
        self,
        kb_dir: Path | str = DEFAULT_KB_DIR,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.k1 = k1
        self.b = b
        self.chunks: list[DocumentChunk] = []
        self._doc_freqs: dict[str, int] = {}
        self._avg_dl: float = 1.0
        self._load_and_index()

    def _load_and_index(self) -> None:
        """Read all `.md` files in `kb_dir` and precompute BM25 document frequencies."""
        if not self.kb_dir.exists():
            return

        for md_file in sorted(self.kb_dir.glob("*.md")):
            self.chunks.extend(_chunk_markdown_file(md_file))

        if not self.chunks:
            return

        total_len = 0
        for chunk in self.chunks:
            total_len += len(chunk.tokens)
            for term in set(chunk.tokens):
                self._doc_freqs[term] = self._doc_freqs.get(term, 0) + 1

        self._avg_dl = max(total_len / len(self.chunks), 1.0)

    def retrieve(self, query: str, top_k: int = 4) -> list[RetrievalHit]:
        """Rank indexed chunks by Okapi BM25 score and return the top-k positive hits."""
        query_terms = _tokenize(query)
        if not query_terms or not self.chunks:
            return []

        n_docs = len(self.chunks)
        scored: list[RetrievalHit] = []

        for chunk in self.chunks:
            dl = len(chunk.tokens)
            if dl == 0:
                continue

            tf_map: dict[str, int] = {}
            for tok in chunk.tokens:
                tf_map[tok] = tf_map.get(tok, 0) + 1

            score = 0.0
            for term in query_terms:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                df = self._doc_freqs.get(term, 0)
                # Standard BM25 IDF with +1 smoothing so common corpus terms stay positive
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avg_dl))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)

            if score > 0.0:
                scored.append(RetrievalHit(chunk=chunk, score=round(score, 3)))

        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]


# ── Module-Level Cached Retriever Instance ────────────────────────────────────
_KB_INSTANCE: BM25KnowledgeBase | None = None


def get_knowledge_base() -> BM25KnowledgeBase:
    """Return a lazily initialized singleton `BM25KnowledgeBase`."""
    global _KB_INSTANCE
    if _KB_INSTANCE is None:
        _KB_INSTANCE = BM25KnowledgeBase()
    return _KB_INSTANCE


# ── Agentic RAG Synthesis Prompt ──────────────────────────────────────────────
AGENTIC_RAG_PROMPT = """
You are an enterprise Agentic RAG Travel Advisory Specialist.

User Query:
{query}

Destination:
{destination}

Retrieval Mode:
{mode}

Verified Knowledge Base Context:
{kb_context}

Supplemental Live Web Context (only populated when KB coverage was insufficient):
{web_context}

Generate concise, actionable travel advisories in clean Markdown covering:
1. **Visa & Entry Requirements**
2. **Local Transit Passes & Budget Optimization**
3. **Packing, Connectivity & Safety Tips**

Rules:
- Ground every claim in the provided context and include inline source citations such as `[Source: visa_and_entry_guides.md#Japan (Tokyo, Kyoto, Osaka)]` or `[Source: Live Web]`.
- Do not fabricate visa fees or policy details not supported by context; note when a traveler should confirm official embassy updates.
"""


# ── Shared Agentic RAG Retrieval & Relevance-Grading Layer ────────────────────
def retrieve_grounded_context(
    user_query: str,
    destination: str,
    web_search_fn: Callable[[str], str] | None = None,
    kb: BM25KnowledgeBase | None = None,
    min_relevance_score: float = 1.6,
    top_k: int = 4,
) -> RAGContext:
    """
    Shared Agentic RAG retrieval layer used directly by domain travel agents:
      1. Retrieve top-k chunks from the curated BM25 travel knowledge base.
      2. Self-grade relevance (`top_score >= min_relevance_score` & destination match).
      3. Autonomously rewrite and run live web fallback (Tavily MCP) when KB coverage is low.
      4. Return grounded context + source citations without requiring a separate LLM agent node.
    """
    retriever = kb or get_knowledge_base()
    expanded_query = f"{destination} {user_query} visa transit budget packing safety"
    hits = retriever.retrieve(expanded_query, top_k=top_k)

    top_score = hits[0].score if hits else 0.0
    dest_tokens = set(_tokenize(destination))
    dest_matched_in_kb = any(
        bool(dest_tokens.intersection(hit.chunk.tokens)) for hit in hits
    ) if dest_tokens else bool(hits)

    # Agentic Relevance Gate: require both strong BM25 score and destination presence in KB
    kb_sufficient = bool(hits) and top_score >= min_relevance_score and dest_matched_in_kb

    used_web_fallback = False
    web_context = "Not required — local knowledge base provided sufficient coverage."

    if not kb_sufficient and web_search_fn is not None:
        used_web_fallback = True
        rewritten_query = (
            f"{destination} tourist visa requirements entry rules local transit pass safety packing tips"
        )
        try:
            web_context = (web_search_fn(rewritten_query) or "").strip()[:2200]
            if not web_context:
                web_context = "Web fallback returned no results."
        except Exception as exc:
            web_context = f"Web fallback unavailable: {exc}"

    if kb_sufficient:
        mode = "KB-Grounded"
    elif hits and used_web_fallback:
        mode = "Hybrid KB + Web Fallback"
    else:
        mode = "Web-Only Fallback"

    citations = [hit.chunk.doc_id for hit in hits]
    if used_web_fallback:
        citations.append("Live Web (Tavily MCP)")

    kb_context = (
        "\n\n".join(
            f"[Source: {h.chunk.doc_id} | score={h.score}]\n{h.chunk.content}"
            for h in hits
        )
        if hits
        else "No matching entries in local knowledge base."
    )

    return RAGContext(
        mode=mode,
        top_score=top_score,
        chunks_used=len(hits),
        citations=citations,
        kb_context=kb_context,
        web_context=web_context,
        used_web_fallback=used_web_fallback,
    )


# ── Optional Standalone Synthesis Helper ──────────────────────────────────────
def run_agentic_rag(
    user_query: str,
    destination: str,
    llm: Any,
    web_search_fn: Callable[[str], str] | None = None,
    kb: BM25KnowledgeBase | None = None,
    min_relevance_score: float = 1.6,
    top_k: int = 4,
) -> AgenticRAGResult:
    """Retrieve grounded context via `retrieve_grounded_context()` and synthesize cited Markdown."""
    ctx = retrieve_grounded_context(
        user_query=user_query,
        destination=destination,
        web_search_fn=web_search_fn,
        kb=kb,
        min_relevance_score=min_relevance_score,
        top_k=top_k,
    )

    prompt = AGENTIC_RAG_PROMPT.format(
        query=user_query,
        destination=destination,
        mode=ctx.mode,
        kb_context=ctx.kb_context,
        web_context=ctx.web_context,
    )

    response = llm.invoke(
        [
            SystemMessage(
                content="You are a grounded enterprise Agentic RAG travel advisor. Always cite sources."
            ),
            HumanMessage(content=prompt),
        ]
    )

    header = (
        f"**Retrieval Mode:** `{ctx.mode}` · "
        f"**KB Chunks:** `{ctx.chunks_used}` · "
        f"**Top BM25 Score:** `{ctx.top_score}`\n\n"
    )
    body = getattr(response, "content", str(response)).strip()
    footer = (
        "\n\n**Sources:** " + ", ".join(f"`{c}`" for c in ctx.citations)
        if ctx.citations
        else ""
    )

    return AgenticRAGResult(
        mode=ctx.mode,
        top_score=ctx.top_score,
        citations=ctx.citations,
        markdown=f"{header}{body}{footer}",
        used_web_fallback=ctx.used_web_fallback,
    )
