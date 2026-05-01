from __future__ import annotations

import hashlib
import json
import math
import time

import redis as redis_lib

from app.core.config import get_settings
from app.rag.embeddings import embed_query

_CACHE_KEY_PREFIX = "sem_cache:"
_INDEX_KEY = "sem_cache_index"


def _get_redis() -> redis_lib.Redis:
    settings = get_settings()
    return redis_lib.from_url(settings.redis_url, decode_responses=True)


def _exact_key(query: str, user_id: int, thread_id: str) -> str:
    # Key is scoped to user + thread — prevents cross-thread cache hits
    raw = f"{user_id}:{thread_id}:{query.strip().lower()}"
    return _CACHE_KEY_PREFIX + hashlib.md5(raw.encode("utf-8")).hexdigest()


def _index_key(user_id: int, thread_id: str) -> str:
    return f"{_INDEX_KEY}:{user_id}:{thread_id}"


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    if mag_a * mag_b < 1e-10:
        return 0.0
    return dot / (mag_a * mag_b)


def cache_lookup(query: str, user_id: int, thread_id: str) -> dict | None:
    settings = get_settings()
    threshold = settings.semantic_cache_threshold
    r = _get_redis()

    # Fast path: exact-text hash match scoped to this user + thread
    exact = r.get(_exact_key(query, user_id, thread_id))
    if exact:
        return json.loads(exact)

    # Slow path: vector similarity over this thread's recent entries only
    idx_key = _index_key(user_id, thread_id)
    index_raw = r.get(idx_key)
    if not index_raw:
        return None

    query_vec = embed_query(query)

    index: list[dict] = json.loads(index_raw)
    best_sim = -1.0
    best_key = None

    for entry in index:
        sim = _cosine(query_vec, entry["embedding"])
        if sim > best_sim:
            best_sim = sim
            best_key = entry["key"]

    if best_sim >= threshold and best_key:
        cached = r.get(_CACHE_KEY_PREFIX + best_key)
        if cached:
            return json.loads(cached)

    return None


def cache_store(query: str, payload: dict, user_id: int, thread_id: str) -> None:
    settings = get_settings()
    r = _get_redis()
    ttl = settings.semantic_cache_ttl

    # Key scoped to user + thread — strict session isolation
    raw = f"{user_id}:{thread_id}:{query.strip().lower()}"
    key = hashlib.md5(raw.encode("utf-8")).hexdigest()
    payload_json = json.dumps(payload)

    r.setex(_CACHE_KEY_PREFIX + key, ttl, payload_json)

    # Maintain a per-thread vector index for near-duplicate matching
    query_vec = embed_query(query)
    idx_key = _index_key(user_id, thread_id)
    index_raw = r.get(idx_key)
    index: list[dict] = json.loads(index_raw) if index_raw else []

    index = [e for e in index if e["key"] != key]
    index.append({"key": key, "embedding": query_vec, "ts": int(time.time())})

    if len(index) > 200:
        index = sorted(index, key=lambda x: x["ts"])[-200:]

    r.setex(idx_key, ttl * 2, json.dumps(index))
