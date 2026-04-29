from __future__ import annotations

import logging
import re
from typing import AsyncIterator

from langchain_core.runnables import RunnableLambda, RunnableSequence

from app.rag.context_optimizer import optimize_context
from app.rag.query_enhancer import enhance_query
from app.rag.reranker import rerank
from app.rag.retrieval import hybrid_retrieve
from app.rag.semantic_cache import cache_lookup, cache_store
from app.services.intent_service import Intent, classify, needs_doc_context
from app.services.llm_service import render_prompt, stream_llm
from app.services.suggestions_service import generate_suggestions

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://[^\s]+", re.I)
_MULTI_NL = re.compile(r"\n{3,}")
# Maximum chunks extracted from a single URL (≈ 40 k chars at 4 k/chunk)
_URL_MAX_CHUNKS = 10
_URL_CHUNK_SIZE = 4000
_URL_CHUNK_OVERLAP = 300

_NOISE_TAGS = [
    "script", "style", "noscript", "nav", "footer", "header",
    "aside", "figure", "figcaption", "form", "button",
]
_CONTENT_IDS = re.compile(r"\b(content|main|article|body|post|entry|text)\b", re.I)
_CONTENT_CLASSES = re.compile(r"\b(content|main|article|post|entry|text|mw-parser-output)\b", re.I)


def _bs_extract_text(html: str) -> str:
    """Extract well-structured plain text from raw HTML using BeautifulSoup."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")

    for tag in soup(_NOISE_TAGS):
        tag.decompose()

    # Prefer a focused content container when available
    main = (
        soup.find("main")
        or soup.find("article")
        or soup.find(id=_CONTENT_IDS)
        or soup.find(class_=_CONTENT_CLASSES)
        or soup.body
        or soup
    )

    lines: list[str] = []
    for elem in main.find_all(
        ["h1", "h2", "h3", "h4", "h5", "p", "li", "pre", "blockquote", "td", "th"]
    ):
        text = elem.get_text(" ", strip=True)
        if len(text) < 3:
            continue
        tag_name = elem.name
        if tag_name in ("h1", "h2", "h3", "h4", "h5"):
            lines.append("\n" + "#" * int(tag_name[1]) + " " + text)
        elif tag_name in ("pre", "blockquote"):
            lines.append("\n```\n" + text + "\n```")
        else:
            lines.append(text)

    return _MULTI_NL.sub("\n\n", "\n".join(lines)).strip()


def _split_into_chunks(text: str, url: str) -> list[dict]:
    """Slice text into overlapping chunks, each tagged as a URL chunk."""
    chunks: list[dict] = []
    pos = 0
    idx = 0
    while pos < len(text) and idx < _URL_MAX_CHUNKS:
        chunk_text = text[pos: pos + _URL_CHUNK_SIZE]
        chunks.append({
            "chunk_id": f"url-{idx}",
            "document_id": 0,
            "filename": url,
            "section_name": "Web Content",
            "page_number": idx,
            "content": chunk_text,
            "fused_score": 1.0,
            "rerank_score": 1.0,
        })
        pos += _URL_CHUNK_SIZE - _URL_CHUNK_OVERLAP
        idx += 1
    return chunks


async def _fetch_url_chunks(url: str) -> list[dict]:
    """Fetch a URL, extract structured text, and return it as multiple RAG chunks."""
    try:
        import httpx

        async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
            resp = await client.get(url, headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
            })
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")

            if "html" in content_type:
                text = _bs_extract_text(resp.text)
            elif "text" in content_type or "json" in content_type:
                text = resp.text.strip()
            else:
                logger.info("[URL_FETCH] unsupported content-type %s for %s", content_type, url)
                return []

        if not text:
            return []

        chunks = _split_into_chunks(text, url)
        logger.info("[URL_FETCH] %s → %d chars → %d chunks", url, len(text), len(chunks))
        return chunks

    except Exception as exc:
        logger.warning("[URL_FETCH] failed for %s: %s", url, exc)
        return []


async def run_rag_pipeline(
    query: str,
    user_id: int,
    user_role: str,
    thread_doc_ids: list[int] | None,
    memory_messages: list[dict],
) -> tuple[AsyncIterator[str], list[dict], list[str]]:
    """
    Full RAG pipeline.
    Returns (token_stream, final_chunks, suggestions).
    """
    # Step 0: Classify intent — zero-latency, no LLM call
    intent = classify(query)
    logger.info("[INTENT] query=%r intent=%s", query, intent.value)

    # Step 1: Semantic cache check (scoped to this user)
    cached = cache_lookup(query, user_id)
    if cached:
        async def _cached_stream():
            yield cached["answer"]
        return _cached_stream(), cached.get("chunks", []), cached.get("suggestions", [])

    # Step 1b: URL detection — fetch and chunk all content for complete coverage
    url_chunks: list[dict] = []
    url_match = _URL_RE.search(query)
    if url_match:
        url = url_match.group(0).rstrip(".,;)")
        logger.info("[URL_FETCH] detected URL in query: %s", url)
        url_chunks = await _fetch_url_chunks(url)

    # Steps 2–5: query enhance → retrieve → rerank → optimize
    pipeline: RunnableSequence = (
        RunnableLambda(_query_enhance_step)
        | RunnableLambda(_retrieve_step)
        | RunnableLambda(_rerank_step)
        | RunnableLambda(_optimize_step)
    )

    state = {
        "query": query,
        "intent": intent,
        "user_id": user_id,
        "user_role": user_role,
        "thread_doc_ids": thread_doc_ids or [],
        "memory_messages": memory_messages,
    }
    result = await pipeline.ainvoke(state)

    # Merge URL-fetched content with retrieved chunks (URL content takes priority)
    chunks = url_chunks + result.get("chunks", [])

    # Step 6: Open-domain fallback — only if NO chunks at all AND user didn't require doc context.
    # Never fall back to general knowledge when we have document context.
    effective_intent = intent.value
    if not chunks and not needs_doc_context(query):
        effective_intent = "openqa"
        logger.info("[INTENT] no chunks found — switching to open-domain path")

    prompt = render_prompt(
        question=query,
        chunks=chunks,
        memory_messages=memory_messages,
        intent=effective_intent,
    )

    # Step 7: Stream LLM response + collect for cache + generate suggestions
    token_stream = stream_llm(prompt)

    async def _caching_stream() -> AsyncIterator[str]:
        full_answer: list[str] = []
        async for token in token_stream:
            full_answer.append(token)
            yield token
        answer = "".join(full_answer)

        suggestions = await generate_suggestions(query, answer, chunks)
        cache_store(query, {"answer": answer, "chunks": chunks, "suggestions": suggestions}, user_id)

        # Emit typed SSE events so the frontend can parse them separately
        if suggestions:
            import json
            yield f"\n[SUGGESTIONS]:{json.dumps(suggestions)}"

    return _caching_stream(), chunks, []


# ── Pipeline step implementations ─────────────────────────────────────────────

async def _query_enhance_step(state: dict) -> dict:
    rewritten, embedding = await enhance_query(state["query"])
    logger.info("[QUERY] original=%r rewritten=%r", state["query"], rewritten)
    return {**state, "rewritten_query": rewritten, "query_embedding": embedding}


def _retrieve_step(state: dict) -> dict:
    try:
        candidates = hybrid_retrieve(
            query=state["rewritten_query"],
            query_embedding=state["query_embedding"],
            user_id=state["user_id"],
            user_role=state["user_role"],
            thread_doc_ids=state.get("thread_doc_ids"),
        )
    except Exception:
        candidates = []

    logger.info(
        "[RETRIEVAL] query=%r candidates=%d top_scores=%s",
        state["query"],
        len(candidates),
        [round(c.get("fused_score", 0.0), 4) for c in candidates[:5]],
    )
    return {**state, "candidates": candidates}


def _rerank_step(state: dict) -> dict:
    from app.core.config import get_settings
    reranked = rerank(
        query=state["rewritten_query"],
        candidates=state["candidates"],
        top_k=get_settings().retrieval_top_k,
    )
    logger.info(
        "[RERANK] top_%d chunks: %s",
        len(reranked),
        [{"file": c.get("filename", "?"), "score": round(c.get("rerank_score", 0.0), 4)}
         for c in reranked[:5]],
    )
    return {**state, "reranked": reranked}


def _optimize_step(state: dict) -> dict:
    optimized = optimize_context(state["query"], state["reranked"])
    logger.info("[CONTEXT] final_chunks=%d", len(optimized))
    return {**state, "chunks": optimized}
