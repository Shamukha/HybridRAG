from __future__ import annotations

import hashlib
import json
import logging
from functools import lru_cache
from typing import Iterable

import redis as redis_lib
from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_EMBED_CACHE_PREFIX = "embed_q:"


@lru_cache(maxsize=1)
def _get_model() -> SentenceTransformer:
    settings = get_settings()
    return SentenceTransformer(settings.embedding_model)


@lru_cache(maxsize=1)
def _get_redis() -> redis_lib.Redis | None:
    try:
        return redis_lib.from_url(get_settings().redis_url, decode_responses=True)
    except Exception:
        return None


def embed_texts(texts: Iterable[str]) -> list[list[float]]:
    import time
    model = _get_model()
    settings = get_settings()
    batch_size = settings.embed_batch_size
    text_list = list(texts)
    n_batches = max(1, (len(text_list) + batch_size - 1) // batch_size)
    t0 = time.perf_counter()
    result = model.encode(text_list, batch_size=batch_size, normalize_embeddings=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    dim = result.shape[1] if len(result.shape) > 1 else len(result[0])
    logger.info(
        "[EMBED:BATCH] texts=%d batches=%d dim=%d elapsed_ms=%.1f",
        len(text_list), n_batches, dim, elapsed_ms,
    )
    return result.tolist()


def embed_query(text: str) -> list[float]:
    """Encode a single query with Redis caching to avoid repeat work."""
    import time
    settings = get_settings()
    key = _EMBED_CACHE_PREFIX + hashlib.md5(text.encode("utf-8")).hexdigest()

    r = _get_redis()
    if r is not None:
        try:
            cached = r.get(key)
            if cached:
                logger.debug("[EMBED:QUERY:CACHE_HIT] key=%s", key[-8:])
                return json.loads(cached)
        except Exception:
            pass

    t0 = time.perf_counter()
    model = _get_model()
    vec = model.encode([text], normalize_embeddings=True)[0].tolist()
    elapsed_ms = (time.perf_counter() - t0) * 1000
    logger.info("[EMBED:QUERY] len=%d dim=%d elapsed_ms=%.1f", len(text), len(vec), elapsed_ms)

    if r is not None:
        try:
            r.setex(key, settings.embed_cache_ttl, json.dumps(vec))
        except Exception:
            pass

    return vec
