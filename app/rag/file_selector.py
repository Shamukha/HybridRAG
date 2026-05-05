from __future__ import annotations

import logging
import re

import numpy as np
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)

_POSITION_RE = re.compile(
    r"\b(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|last|previous|latest|recent)\b",
    re.I,
)

# When the user asks about all files collectively, skip file selection entirely.
_ALL_FILES_RE = re.compile(
    r"\b(each (file|document)|all (files|documents|of them)|every (file|document)|"
    r"both files|all three|all four|all five|each one|overview of (all|each)|"
    r"purpose of (each|all|every)|compare (all|the files|them)|"
    r"summarize (all|each|every)|tell me about (all|each|every|the files)|"
    r"explain (these|all|each|every|the) (files|documents)|"
    r"these (files|documents)|what (are|do) (these|all) (files|documents)|"
    r"describe (these|all|each|every) (files|documents)|"
    r"what('s| is) in (these|all|each|the) (files|documents)|"
    r"(show|give) me (all|everything|overview))\b",
    re.I,
)
_POSITION_MAP: dict[str, int] = {
    "first": 0,  "1st": 0,
    "second": 1, "2nd": 1,
    "third": 2,  "3rd": 2,
    "fourth": 3, "4th": 3,
    "fifth": 4,  "5th": 4,
    "last": -1, "previous": -1, "latest": -1, "recent": -1,
}

# Cosine similarity must exceed this to confidently pick a single file.
_SEMANTIC_THRESHOLD = 0.35
# BM25 keyword score must exceed this (relative to the max across docs) to win on keywords alone.
_KEYWORD_DOMINANCE_RATIO = 0.6   # top doc must have ≥60% of its own score vs next-best
_KEYWORD_MIN_SCORE = 0.5         # absolute minimum BM25 score to trust keyword selection


def _tokenize(text: str) -> list[str]:
    return [t for t in re.sub(r"[^\w\s]", " ", text.lower()).split() if len(t) > 1]


def _cosine(a: list[float], b: list[float]) -> float:
    va = np.array(a, dtype=np.float32)
    vb = np.array(b, dtype=np.float32)
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    return float(np.dot(va, vb) / (na * nb)) if na > 1e-8 and nb > 1e-8 else 0.0


def _doc_description(doc: dict) -> str:
    """Build a text description for a file that can be embedded for semantic matching."""
    summary = (doc.get("metadata_json") or {}).get("summary", "")
    name = doc.get("filename", "")
    return f"{name}: {summary}" if summary else name


def _keyword_bm25_select(query: str, docs_meta: list[dict]) -> list[int] | None:
    """
    Score the query against each document's pre-extracted keyword list using BM25.

    Returns selected doc IDs if one document clearly dominates, or None to fall
    through to semantic similarity.  Uses pre-computed keywords stored during
    ingestion in metadata_json["keywords"]; gracefully skips docs with no keywords.
    """
    keyword_lists = [
        (doc.get("metadata_json") or {}).get("keywords", [])
        for doc in docs_meta
    ]
    if not any(keyword_lists):
        return None  # no keywords available → fall through

    # Build per-doc corpus from keyword lists (pad empty lists so BM25 doesn't crash)
    corpus = [_tokenize(" ".join(kws)) or ["__empty__"] for kws in keyword_lists]
    query_tokens = _tokenize(query)
    if not query_tokens:
        return None

    try:
        bm25 = BM25Okapi(corpus)
        raw_scores = bm25.get_scores(query_tokens).tolist()
    except Exception:
        return None

    best_idx = int(np.argmax(raw_scores))
    best_score = raw_scores[best_idx]

    logger.info(
        "[FILE_SELECT] keyword BM25 scores: %s",
        [{"file": d["filename"], "score": round(s, 3)} for d, s in zip(docs_meta, raw_scores)],
    )

    if best_score < _KEYWORD_MIN_SCORE:
        return None  # scores too low to be meaningful

    # Check dominance: top doc must be clearly ahead of the second-best
    sorted_scores = sorted(raw_scores, reverse=True)
    second_best = sorted_scores[1] if len(sorted_scores) > 1 else 0.0
    if second_best > 0 and (best_score - second_best) / best_score < _KEYWORD_DOMINANCE_RATIO:
        return None  # too close to call — fall through to semantic

    selected_id = docs_meta[best_idx]["id"]
    logger.info(
        "[FILE_SELECT] keyword pick doc_id=%s score=%.3f (2nd=%.3f)",
        selected_id, best_score, second_best,
    )
    return [selected_id]


def _name_match(query_lower: str, docs_meta: list[dict]) -> list[int] | None:
    """Match by exact filename or filename stem in the query."""
    named = [d for d in docs_meta if d["filename"].lower() in query_lower]
    if named:
        ids = [d["id"] for d in named]
        logger.info("[FILE_SELECT] explicit name match → doc_ids=%s", ids)
        return ids
    for doc in docs_meta:
        stem = doc["filename"].rsplit(".", 1)[0].lower().replace("_", " ").replace("-", " ")
        if stem and stem in query_lower:
            logger.info("[FILE_SELECT] stem match '%s' → doc_id=%s", stem, doc["id"])
            return [doc["id"]]
    return None


def _positional_match(query_lower: str, docs_meta: list[dict]) -> list[int] | None:
    """Match by positional reference: 'first file', 'last document', etc."""
    match = _POSITION_RE.search(query_lower)
    if not match:
        return None
    idx = _POSITION_MAP.get(match.group(1).lower())
    if idx is None:
        return None
    try:
        selected = docs_meta[idx]
        logger.info("[FILE_SELECT] positional '%s' → doc_id=%s", match.group(1), selected["id"])
        return [selected["id"]]
    except IndexError:
        return None


def _semantic_match(query_embedding: list[float], docs_meta: list[dict]) -> list[int]:
    """Cosine similarity between query embedding and each document's description embedding."""
    from app.rag.embeddings import embed_query  # lazy import to avoid circular

    descriptions = [_doc_description(d) for d in docs_meta]
    scores = [_cosine(query_embedding, embed_query(desc)) for desc in descriptions]
    best_idx = int(np.argmax(scores))
    best_score = scores[best_idx]

    logger.info(
        "[FILE_SELECT] semantic scores: %s",
        [{"file": d["filename"], "score": round(s, 4)} for d, s in zip(docs_meta, scores)],
    )
    if best_score >= _SEMANTIC_THRESHOLD:
        selected_id = docs_meta[best_idx]["id"]
        logger.info("[FILE_SELECT] semantic pick doc_id=%s score=%.4f", selected_id, best_score)
        return [selected_id]
    logger.info(
        "[FILE_SELECT] no confident match (best=%.4f < %.2f) — using all %d docs",
        best_score, _SEMANTIC_THRESHOLD, len(docs_meta),
    )
    return [d["id"] for d in docs_meta]


def select_retrieval_files(
    query: str,
    query_embedding: list[float],
    docs_meta: list[dict],
) -> list[int]:
    """
    Return the document IDs that best match the query for retrieval scoping.

    Priority order:
      1. Explicit filename / stem mention in the query text.
      2. Positional reference ("first file", "second document", etc.).
      3. Keyword BM25 — query vs. pre-extracted document keywords (no embedding cost).
      4. Semantic cosine similarity between query embedding and each file's description.
      5. Fallback — no confident match → return all doc IDs.

    Each dict in docs_meta must contain: id (int), filename (str), metadata_json (dict).
    metadata_json may have "summary" and "keywords" keys set during ingestion.
    """
    if not docs_meta:
        return []
    if len(docs_meta) == 1:
        return [docs_meta[0]["id"]]

    query_lower = query.lower()

    if _ALL_FILES_RE.search(query_lower):
        ids = [d["id"] for d in docs_meta]
        logger.info("[FILE_SELECT] all-files intent → using all %d docs", len(ids))
        return ids

    return (
        _name_match(query_lower, docs_meta)
        or _positional_match(query_lower, docs_meta)
        or _keyword_bm25_select(query, docs_meta)
        or _semantic_match(query_embedding, docs_meta)
    )
