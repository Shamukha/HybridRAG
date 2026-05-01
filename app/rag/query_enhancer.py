from __future__ import annotations

import asyncio
import logging

import httpx

from app.core.config import get_settings
from app.rag.embeddings import embed_query

logger = logging.getLogger(__name__)

_COMPLEX_SIGNALS = ("why", "how", "explain", "compare", "difference", "analyze", "describe")
_HYDE_TIMEOUT_S = 2.5


async def _call_llm_quick(prompt: str, max_tokens: int = 80) -> str:
    """Lightweight non-streaming NVIDIA call for HyDE/HyPE — strict 2.5s timeout."""
    settings = get_settings()
    if not settings.nvidia_api_key:
        return ""
    try:
        payload = {
            "model": settings.nvidia_model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.1,
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=_HYDE_TIMEOUT_S) as client:
            res = await client.post(
                "https://integrate.api.nvidia.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.nvidia_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            res.raise_for_status()
            data = res.json()
        if "choices" in data and data["choices"]:
            return data["choices"][0]["message"]["content"].strip()
    except Exception:
        pass
    return ""


async def hyde_generate(query: str) -> str:
    """
    HyDE — Hypothetical Document Embeddings.
    Generates a short factual passage that WOULD answer the query.
    Embedding this passage alongside the query bridges the vocabulary gap
    between how questions are phrased and how documents are written.
    """
    prompt = (
        "Write a single short factual passage (2-3 sentences) that directly answers "
        "the question below. Output ONLY the passage, no headings or extra text.\n\n"
        "Question: " + query
    )
    return await _call_llm_quick(prompt, max_tokens=96)


async def hype_generate(query: str) -> str:
    """
    HyPE — Hypothetical Prompt Embeddings (query-side).
    Rewrites the query into a keyword-rich, retrieval-optimised form.
    Averaging this embedding with the original broadens the retrieval cone
    to cover terminology that the documents use but the query doesn't.
    """
    prompt = (
        "Rewrite the following search query to be more specific, keyword-rich, and "
        "retrieval-friendly for a document search engine. "
        "Output ONLY the rewritten query, nothing else.\n\n"
        "Query: " + query
    )
    return await _call_llm_quick(prompt, max_tokens=60)


def _is_complex(query: str) -> bool:
    lower = query.lower()
    return len(query.split()) > 8 and any(w in lower for w in _COMPLEX_SIGNALS)


async def enhance_query(query: str) -> tuple[str, list[float]]:
    """
    Returns (effective_query, query_embedding) enhanced by:

    - HyPE (all queries): rewrite the query to keyword-rich form; average
      embedding with the original to broaden the retrieval cone.
    - HyDE (complex queries): generate a hypothetical passage that answers
      the query; include its embedding so the ANN finds document chunks
      that look like the answer, not just the question.

    Both run concurrently with the base embedding. If either times out or
    fails, the pipeline falls back gracefully to the plain query embedding.
    """
    base_embed_task = asyncio.create_task(asyncio.to_thread(embed_query, query))

    # HyPE runs for every query
    hype_task = asyncio.create_task(hype_generate(query))

    # HyDE runs only for complex analytical queries where vocabulary gap is larger
    hyde_task: asyncio.Task | None = None
    if _is_complex(query):
        hyde_task = asyncio.create_task(hyde_generate(query))

    rewritten = ""
    try:
        rewritten = await asyncio.wait_for(hype_task, timeout=_HYDE_TIMEOUT_S)
    except Exception:
        hype_task.cancel()

    hypothetical = ""
    if hyde_task is not None:
        try:
            hypothetical = await asyncio.wait_for(hyde_task, timeout=_HYDE_TIMEOUT_S)
        except Exception:
            hyde_task.cancel()

    extras = [p for p in (rewritten, hypothetical) if p]
    if extras:
        base_embed_task.cancel()
        combined = "\n".join([query] + extras)
        logger.info(
            "[QUERY_ENHANCE] HyPE=%s HyDE=%s query=%r",
            bool(rewritten), bool(hypothetical), query[:80],
        )
        embedding = await asyncio.to_thread(embed_query, combined)
        return query, embedding

    return query, await base_embed_task
