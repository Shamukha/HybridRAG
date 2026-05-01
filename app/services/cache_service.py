import hashlib
import json

import redis

from app.core.config import get_settings

_RETRIEVAL_PREFIX = "ret:"


def _redis():
    return redis.from_url(get_settings().redis_url, decode_responses=True)


def _retrieval_key(
    query: str, user_id: int, user_role: str, doc_ids: list[int], thread_id: str
) -> str:
    # thread_id ensures two threads never share retrieval results, even for identical queries
    raw = f"{query}|{user_id}|{user_role}|{thread_id}|{sorted(doc_ids)}"
    return _RETRIEVAL_PREFIX + hashlib.md5(raw.encode()).hexdigest()


def get_retrieval_cache(
    query: str, user_id: int, user_role: str, doc_ids: list[int], thread_id: str = ""
) -> list[dict] | None:
    key = _retrieval_key(query, user_id, user_role, doc_ids, thread_id)
    raw = _redis().get(key)
    return json.loads(raw) if raw else None


def set_retrieval_cache(
    query: str,
    user_id: int,
    user_role: str,
    doc_ids: list[int],
    candidates: list[dict],
    thread_id: str = "",
) -> None:
    key = _retrieval_key(query, user_id, user_role, doc_ids, thread_id)
    ttl = get_settings().retrieval_cache_ttl
    _redis().setex(key, ttl, json.dumps(candidates))


class Cache:
    def __init__(self):
        self.client = redis.from_url(get_settings().redis_url, decode_responses=True)

    def get_json(self, key: str):
        raw = self.client.get(key)
        return json.loads(raw) if raw else None

    def set_json(self, key: str, value: dict, ttl_seconds: int = 300):
        self.client.setex(key, ttl_seconds, json.dumps(value))
