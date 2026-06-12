from __future__ import annotations

import logging

from rank_bm25 import BM25Okapi

from app.core.config import get_settings
from app.rag.vector_store import MilvusVectorStore
from app.services.cache_service import get_retrieval_cache, set_retrieval_cache

logger = logging.getLogger(__name__)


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
    thread_id: str = "",
    partition_names: list[str] | None = None,
) -> list[dict]:
    """Hybrid dense+sparse retrieval with optional partition pruning.

    partition_names — when supplied, Milvus searches only those partitions
    instead of the full collection.  Built by the caller from thread doc owners;
    falls back to None (full scan) when owner info is unavailable.
    """
    settings = get_settings()
    candidate_k = candidate_k or settings.retrieval_candidate_k
    doc_ids = thread_doc_ids or []

    logger.info("[RETRIEVAL:START] thread=%s query=%r doc_ids=%s", thread_id, query[:80], doc_ids)

    # Strict thread isolation: zero linked docs → no global search
    if thread_doc_ids is not None and len(thread_doc_ids) == 0:
        logger.info("[RETRIEVAL:SKIP] thread=%s no thread docs → returning empty", thread_id)
        return []

    # Level-2 cache: per-thread — two threads with the same query never share results
    cached = get_retrieval_cache(query, user_id, user_role, doc_ids, thread_id)
    if cached is not None:
        logger.info("[RETRIEVAL:CACHE_HIT] thread=%s hits=%d", thread_id, len(cached))
        return cached

    store = MilvusVectorStore()

    # Stage 1: RBAC pre-filter + ANN vector search scoped to this thread's documents
    try:
        dense_hits = store.search(
            query_vector=query_embedding,
            limit=candidate_k,
            user_id=user_id,
            user_role=user_role,
            extra_doc_ids=thread_doc_ids,
            partition_names=partition_names,
        )
    except Exception as exc:
        logger.error(
            "[RETRIEVAL:SEARCH_ERROR] thread=%s Dense search failed: %s (type: %s)",
            thread_id, exc, type(exc).__name__, exc_info=True,
        )
        return []
    
    logger.info("[RETRIEVAL:DENSE] thread=%s hits=%d top_score=%.4f",
                thread_id, len(dense_hits),
                dense_hits[0]["score"] if dense_hits else 0.0)

    if not dense_hits:
        logger.info("[RETRIEVAL:EMPTY] thread=%s Milvus returned 0 hits", thread_id)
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

    # Stage 4: For thread-scoped retrieval skip the quality gate; let the reranker decide.
    # For global (unconstrained) searches, keep the quality gate to avoid noise.
    if thread_doc_ids:
        result = sorted(dense_hits, key=lambda x: x["fused_score"], reverse=True)[:candidate_k]
    else:
        filtered = [h for h in dense_hits if h["fused_score"] >= 0.12]
        filtered.sort(key=lambda x: x["fused_score"], reverse=True)
        result = filtered[:candidate_k]

    logger.info("[RETRIEVAL:FUSED] thread=%s result=%d chunks top_fused=%.4f",
                thread_id, len(result),
                result[0]["fused_score"] if result else 0.0)

    try:
        set_retrieval_cache(query, user_id, user_role, doc_ids, result, thread_id)
    except Exception:
        pass

    return result
