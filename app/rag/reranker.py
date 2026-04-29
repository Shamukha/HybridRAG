from __future__ import annotations

import logging
from functools import lru_cache

from sentence_transformers import CrossEncoder

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_CROSS_ENCODER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def _get_reranker() -> CrossEncoder:
    settings = get_settings()
    model_name = getattr(settings, "reranker_model", _CROSS_ENCODER_MODEL)
    try:
        return CrossEncoder(model_name)
    except Exception:
        logger.warning("Could not load %s, falling back to %s", model_name, _CROSS_ENCODER_MODEL)
        return CrossEncoder(_CROSS_ENCODER_MODEL)


def rerank(query: str, candidates: list[dict], top_k: int = 8) -> list[dict]:
    if not candidates:
        return []

    try:
        reranker = _get_reranker()
        pairs = [[query, c["content"]] for c in candidates]
        raw_scores = reranker.predict(pairs)

        if not hasattr(raw_scores, "__iter__"):
            raw_scores = [float(raw_scores)]
        scores = [float(s) for s in raw_scores]

        # Sigmoid normalise to [0, 1]
        import math
        scores = [1 / (1 + math.exp(-s)) for s in scores]

        scored = sorted(zip(candidates, scores), key=lambda x: x[1], reverse=True)
        return [{**cand, "rerank_score": score} for cand, score in scored[:top_k]]
    except Exception as exc:
        logger.error("Reranker failed (%s) — returning candidates unranked", exc)
        return [{**c, "rerank_score": c.get("fused_score", 0.0)} for c in candidates[:top_k]]
