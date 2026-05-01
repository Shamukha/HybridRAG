"""
Map-reduce summarisation for comprehensive URL content queries.

Map  : summarise each batch of 5 chunks in parallel (LLM call per batch)
Reduce: merge all batch summaries into one structured final answer (1 LLM call)

Handles pages with 40+ chunks without exceeding the context window.
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)

_BATCH_SIZE = 5          # chunks per map step
_MAP_MAX_TOKENS = 300
_REDUCE_MAX_TOKENS = 1200
_MAX_CONTENT_CHARS = 3000  # per chunk, to stay within token limits


def _chunk_text(chunk: dict) -> str:
    section = chunk.get("section_name") or "Section"
    page = chunk.get("page_number", "")
    content = (chunk.get("content") or "")[:_MAX_CONTENT_CHARS]
    return f"[{section} | Part {page}]\n{content}"


async def _summarise_batch(chunks: list[dict], query: str, batch_idx: int) -> str:
    from app.services.llm_service import call_llm

    content = "\n\n".join(_chunk_text(c) for c in chunks)
    prompt = (
        f"Extract all key facts and information from the text below that are relevant to: {query!r}\n\n"
        f"{content}\n\n"
        "Write a concise summary (4-7 sentences). Include all important facts, figures, and details:"
    )
    try:
        result = await call_llm(prompt)
        return result.strip()
    except Exception as exc:
        logger.warning("[MAP_REDUCE] batch %d failed: %s", batch_idx, exc)
        return "\n".join((c.get("content") or "")[:300] for c in chunks)


async def map_reduce_answer(chunks: list[dict], query: str) -> str:
    """
    Full map-reduce over URL chunks.
    Returns a comprehensive answer string (not a stream — caller wraps it).
    """
    if not chunks:
        return ""

    ordered = sorted(chunks, key=lambda c: int(c.get("page_number") or 0))
    batches = [ordered[i: i + _BATCH_SIZE] for i in range(0, len(ordered), _BATCH_SIZE)]

    logger.info("[MAP_REDUCE] %d chunks → %d batches", len(ordered), len(batches))

    summaries = await asyncio.gather(
        *[_summarise_batch(batch, query, i) for i, batch in enumerate(batches)]
    )
    summaries = [s for s in summaries if s.strip()]

    if not summaries:
        return ""
    if len(summaries) == 1:
        return summaries[0]

    combined = "\n\n".join(
        f"### Segment {i + 1}\n{s}" for i, s in enumerate(summaries)
    )
    reduce_prompt = (
        f"Using the following content segments extracted from a webpage, "
        f"answer this request comprehensively: {query!r}\n\n"
        f"{combined}\n\n"
        "Write a well-structured, complete response. Use headings where appropriate. "
        "Cover every important point without repetition:"
    )
    try:
        from app.services.llm_service import call_llm
        result = await call_llm(reduce_prompt)
        logger.info("[MAP_REDUCE] reduce complete (%d chars)", len(result))
        return result.strip()
    except Exception as exc:
        logger.warning("[MAP_REDUCE] reduce failed: %s", exc)
        return combined
