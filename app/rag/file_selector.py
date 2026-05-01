from __future__ import annotations

import logging
import re

import numpy as np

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
    # negative index → from the end of the list
    "last": -1, "previous": -1, "latest": -1, "recent": -1,
}

# Cosine similarity must exceed this to confidently pick a single file.
# Below this, we fall back to searching all thread docs.
_SEMANTIC_THRESHOLD = 0.35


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


def select_retrieval_files(
    query: str,
    query_embedding: list[float],
    docs_meta: list[dict],
) -> list[int]:
    """
    Return the document IDs that best match the query for retrieval scoping.

    Priority order:
      1. Explicit filename mention in the query text.
      2. Positional reference ("first file", "second document", "previous", etc.).
      3. Semantic cosine similarity between query embedding and each file's description.
      4. Fallback — no confident match → return all doc IDs (no restriction).

    Each dict in docs_meta must contain: id (int), filename (str), metadata_json (dict).
    metadata_json may have a "summary" key set during ingestion.
    """
    if not docs_meta:
        return []
    if len(docs_meta) == 1:
        return [docs_meta[0]["id"]]

    query_lower = query.lower()

    # ── 0. "All files" intent — skip selection, use everything ───────────────
    if _ALL_FILES_RE.search(query_lower):
        ids = [d["id"] for d in docs_meta]
        logger.info("[FILE_SELECT] all-files intent detected → using all %d docs", len(ids))
        return ids

    # ── 1. Explicit filename mention ──────────────────────────────────────────
    named = [d for d in docs_meta if d["filename"].lower() in query_lower]
    if named:
        ids = [d["id"] for d in named]
        logger.info("[FILE_SELECT] explicit name match → doc_ids=%s", ids)
        return ids

    # Also match stem (without extension) for natural references like "invoice" → invoice.pdf
    for doc in docs_meta:
        stem = doc["filename"].rsplit(".", 1)[0].lower().replace("_", " ").replace("-", " ")
        if stem and stem in query_lower:
            logger.info("[FILE_SELECT] stem match '%s' → doc_id=%s", stem, doc["id"])
            return [doc["id"]]

    # ── 2. Positional reference ───────────────────────────────────────────────
    match = _POSITION_RE.search(query_lower)
    if match:
        key = match.group(1).lower()
        idx = _POSITION_MAP.get(key)
        if idx is not None:
            try:
                selected = docs_meta[idx]
                logger.info("[FILE_SELECT] positional '%s' → doc_id=%s", key, selected["id"])
                return [selected["id"]]
            except IndexError:
                pass

    # ── 3. Semantic similarity ────────────────────────────────────────────────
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
        logger.info(
            "[FILE_SELECT] semantic pick doc_id=%s score=%.4f", selected_id, best_score
        )
        return [selected_id]

    # ── 4. Fallback: search across all thread docs ────────────────────────────
    logger.info(
        "[FILE_SELECT] no confident match (best=%.4f < %.2f) — using all %d docs",
        best_score, _SEMANTIC_THRESHOLD, len(docs_meta),
    )
    return [d["id"] for d in docs_meta]
