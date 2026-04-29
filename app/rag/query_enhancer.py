from __future__ import annotations

import asyncio
import logging

import httpx

from app.core.config import get_settings
from app.rag.embeddings import embed_query

logger = logging.getLogger(__name__)

_COMPLEX_SIGNALS = ("why", "how", "explain", "compare", "difference", "analyze", "describe")
_HYDE_TIMEOUT_S = 4.0


async def _call_llm_raw(prompt: str, max_tokens: int = 96) -> str:
    settings = get_settings()
    if not settings.databricks_url or not settings.databricks_token or not settings.databricks_model:
        return ""

    endpoint = f"{settings.databricks_url.rstrip('/')}/{settings.databricks_model}/invocations"
    headers = {
        "Authorization": f"Bearer {settings.databricks_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.0,
    }
    try:
        async with httpx.AsyncClient(timeout=_HYDE_TIMEOUT_S) as client:
            res = await client.post(endpoint, headers=headers, json=payload)
            res.raise_for_status()
            data = res.json()
        if "choices" in data and data["choices"]:
            return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""
    return ""


async def hyde_generate(query: str) -> str:
    """HyDE: short hypothetical answer; embedded together with the query for better recall."""
    prompt = (
        "Write a single short factual sentence that would directly answer the question below. "
        "Output only the sentence.\n\nQuestion: " + query
    )
    return await _call_llm_raw(prompt, max_tokens=80)


def _is_complex(query: str) -> bool:
    lower = query.lower()
    return len(query.split()) > 8 and any(w in lower for w in _COMPLEX_SIGNALS)


async def enhance_query(query: str) -> tuple[str, list[float]]:
    """
    Returns (effective_query, query_embedding).

    Fast path for short queries: skip LLM entirely.
    Complex queries: optionally augment with a HyDE pseudo-answer (best-effort, bounded).
    The LLM-rewrite (HyPE) step is removed — its quality gain rarely justifies the latency.
    """
    # Run HyDE concurrently with the baseline embedding so we never block on it
    base_embed_task = asyncio.create_task(asyncio.to_thread(embed_query, query))

    if not _is_complex(query):
        embedding = await base_embed_task
        return query, embedding

    hyde_task = asyncio.create_task(hyde_generate(query))
    try:
        hypothetical = await asyncio.wait_for(hyde_task, timeout=_HYDE_TIMEOUT_S)
    except asyncio.TimeoutError:
        hyde_task.cancel()
        hypothetical = ""

    if hypothetical:
        # Re-embed with the augmented text; cancel the baseline if not yet done
        base_embed_task.cancel()
        embedding = await asyncio.to_thread(embed_query, f"{query}\n{hypothetical}")
        return query, embedding

    embedding = await base_embed_task
    return query, embedding
