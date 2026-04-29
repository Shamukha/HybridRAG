from __future__ import annotations

from rank_bm25 import BM25Okapi

from app.core.config import get_settings
from app.rag.vector_store import MilvusVectorStore
from app.services.cache_service import get_retrieval_cache, set_retrieval_cache


def _tokenize(text: str) -> list[str]:
    return [t for t in text.lower().split() if t]


def _minmax(scores: list[float]) -> list[float]:
    if not scores:
        return []
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-8:
        return [0.0] * len(scores)
    return [(s - lo) / (hi - lo) for s in scores]


def hybrid_retrieve(
    query: str,
    query_embedding: list[float],
    user_id: int,
    user_role: str,
    candidate_k: int | None = None,
    thread_doc_ids: list[int] | None = None,
) -> list[dict]:
    settings = get_settings()
    candidate_k = candidate_k or settings.retrieval_candidate_k
    doc_ids = thread_doc_ids or []

    # Level-2 cache: skip ANN + BM25 if we've seen this query recently
    cached = get_retrieval_cache(query, user_id, user_role, doc_ids)
    if cached is not None:
        return cached

    store = MilvusVectorStore()

    # Stage 1: RBAC pre-filter + ANN vector search (dense)
    dense_hits = store.search(
        query_vector=query_embedding,
        limit=candidate_k,
        user_id=user_id,
        user_role=user_role,
        extra_doc_ids=thread_doc_ids,
    )

    if not dense_hits:
        return []

    # Stage 2: BM25 sparse retrieval over the dense candidates
    corpus = [h["content"] for h in dense_hits]
    bm25 = BM25Okapi([_tokenize(t) for t in corpus])
    raw_kw_scores = bm25.get_scores(_tokenize(query)).tolist()
    kw_norm = _minmax(raw_kw_scores)

    # Stage 3: Score fusion (dense + sparse)
    for idx, hit in enumerate(dense_hits):
        dense_score = hit["score"]
        sparse_score = kw_norm[idx] if idx < len(kw_norm) else 0.0
        hit["fused_score"] = round(0.7 * dense_score + 0.3 * sparse_score, 6)

    # Stage 4: Post-filter — drop very low confidence
    filtered = [h for h in dense_hits if h["fused_score"] > 0.05]
    filtered.sort(key=lambda x: x["fused_score"], reverse=True)
    result = filtered[:candidate_k]

    # Store in Level-2 cache for subsequent identical queries
    try:
        set_retrieval_cache(query, user_id, user_role, doc_ids, result)
    except Exception:
        pass

    return result
