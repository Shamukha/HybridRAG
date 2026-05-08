"""
URL ingestion: fetch → clean → chunk → embed → cache per-thread in Redis.

Enables:
  - Semantic Q&A across ALL page content (cosine search over every chunk)
  - Map-reduce summarisation for "tell me everything" queries
  - Follow-up questions without re-fetching (24-hour cache)
"""
from __future__ import annotations

import hashlib
import json
import logging

import numpy as np

logger = logging.getLogger(__name__)

_CACHE_PREFIX = "url_doc:"
_TTL_SECONDS = 86_400  # 24 hours


# ── Key helpers ───────────────────────────────────────────────────────────────

def _url_key(thread_id: str, url: str) -> str:
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    return f"{_CACHE_PREFIX}{thread_id}:{h}"


def _thread_pattern(thread_id: str) -> str:
    return f"{_CACHE_PREFIX}{thread_id}:*"


def _redis():
    from app.services.cache_service import Cache
    return Cache().client


# ── Ingestion ─────────────────────────────────────────────────────────────────

async def ingest_url(thread_id: str, url: str) -> bool:
    """
    Fetch the URL, embed every chunk, and cache all of them in Redis.
    Returns True on success, False if the page produced no usable text.
    embed_texts is CPU-bound (sentence-transformers); run in a thread to
    avoid blocking the asyncio event loop during ingestion.
    """
    import asyncio
    from app.services.orchestration_service import _fetch_url_chunks  # reuse existing fetcher
    from app.rag.embeddings import embed_texts

    raw_chunks = await _fetch_url_chunks(url)
    if not raw_chunks:
        logger.warning("[URL_INGEST] thread=%s no content from %s", thread_id, url)
        return False

    texts = [c["content"] for c in raw_chunks]
    logger.info("[URL_INGEST] thread=%s embedding %d chunks for %s", thread_id, len(texts), url)
    embeddings = await asyncio.to_thread(embed_texts, texts)

    enriched = [
        {**chunk, "embedding": emb, "source_url": url}
        for chunk, emb in zip(raw_chunks, embeddings)
    ]

    try:
        r = _redis()
        r.setex(_url_key(thread_id, url), _TTL_SECONDS, json.dumps(enriched))
        logger.info(
            "[URL_INGEST] thread=%s stored %d chunks for %s",
            thread_id, len(enriched), url,
        )
        return True
    except Exception as exc:
        logger.warning("[URL_INGEST] cache write failed: %s", exc)
        return False


# ── Retrieval ─────────────────────────────────────────────────────────────────

def has_url_cache(thread_id: str) -> bool:
    """True if this thread has any cached URL content."""
    try:
        return bool(next(_redis().scan_iter(_thread_pattern(thread_id)), None))
    except Exception:
        return False


def get_all_url_chunks(thread_id: str) -> list[dict]:
    """Return every cached URL chunk for this thread (all URLs, embeddings included)."""
    try:
        r = _redis()
        all_chunks: list[dict] = []
        for key in r.scan_iter(_thread_pattern(thread_id)):
            raw = r.get(key)
            if raw:
                all_chunks.extend(json.loads(raw))
        return all_chunks
    except Exception:
        return []


def search_url_chunks(
    thread_id: str,
    query_embedding: list[float],
    top_k: int = 8,
) -> list[dict]:
    """
    Cosine-similarity search over all cached URL chunks.
    Returns top_k chunks with fused_score and rerank_score set, embedding stripped.
    """
    chunks = get_all_url_chunks(thread_id)
    if not chunks:
        return []

    q = np.array(query_embedding, dtype=np.float32)
    q_norm = float(np.linalg.norm(q))

    scored: list[tuple[float, dict]] = []
    for chunk in chunks:
        emb = chunk.get("embedding")
        if not emb:
            continue
        v = np.array(emb, dtype=np.float32)
        v_norm = float(np.linalg.norm(v))
        if q_norm < 1e-8 or v_norm < 1e-8:
            score = 0.0
        else:
            score = float(np.dot(q, v) / (q_norm * v_norm))
        scored.append((score, chunk))

    scored.sort(reverse=True, key=lambda t: t[0])
    return [
        {
            **{k: v for k, v in c.items() if k != "embedding"},
            "fused_score": round(s, 6),
            "rerank_score": round(s, 6),
        }
        for s, c in scored[:top_k]
    ]
