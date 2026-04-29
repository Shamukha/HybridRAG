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
    model = _get_model()
    batch_size = get_settings().embed_batch_size
    result = model.encode(list(texts), batch_size=batch_size, normalize_embeddings=True)
    return result.tolist()


def embed_query(text: str) -> list[float]:
    """Encode a single query with Redis caching to avoid repeat work."""
    settings = get_settings()
    key = _EMBED_CACHE_PREFIX + hashlib.md5(text.encode("utf-8")).hexdigest()

    r = _get_redis()
    if r is not None:
        try:
            cached = r.get(key)
            if cached:
                return json.loads(cached)
        except Exception:
            pass

    model = _get_model()
    vec = model.encode([text], normalize_embeddings=True)[0].tolist()

    if r is not None:
        try:
            r.setex(key, settings.embed_cache_ttl, json.dumps(vec))
        except Exception:
            pass

    return vec
