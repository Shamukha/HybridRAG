from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from app.core.config import get_settings


@dataclass
class Chunk:
    text: str
    meta: dict = field(default_factory=dict)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


# ── Stage 1: Structure-aware splitting ────────────────────────────────────────

# Split into three focused patterns to keep individual complexity low.
_H_MARKDOWN = re.compile(r"(?m)^#{1,6}\s.+")
_H_ALLCAPS = re.compile(r"(?m)^[A-Z][A-Z\s]{4,}:?$")
_H_STRUCTURAL = re.compile(r"(?m)^(?:Slide|Section|Chapter)\s+\d+[^\n]*")


def _find_headings(text: str) -> list[re.Match]:
    """Return all heading matches sorted by position."""
    matches = (
        list(_H_MARKDOWN.finditer(text))
        + list(_H_ALLCAPS.finditer(text))
        + list(_H_STRUCTURAL.finditer(text))
    )
    return sorted(matches, key=lambda m: m.start())


def _structure_split(text: str) -> list[tuple[str, str]]:
    """Return list of (section_name, section_text)."""
    sections: list[tuple[str, str]] = []
    pos = 0
    current_heading = "Introduction"

    for match in _find_headings(text):
        segment = text[pos:match.start()].strip()
        if segment:
            sections.append((current_heading, segment))
        current_heading = match.group(0).strip("# ").strip()
        pos = match.end()

    remainder = text[pos:].strip()
    if remainder:
        sections.append((current_heading, remainder))

    return sections or [("Document", text)]


# ── Stage 2: Sliding Window ────────────────────────────────────────────────────

def _sliding_window(text: str, chunk_size: int, overlap: int) -> list[str]:
    text = _clean(text)
    if not text:
        return []

    words = text.split()
    if len(words) <= chunk_size:
        return [text]

    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start += step

    return chunks


# ── Stage 3: Recursive fallback ───────────────────────────────────────────────

def _split_by_sep(text: str, sep: str, chunk_size: int, overlap: int) -> list[str] | None:
    """Try splitting on sep; return result or None if sep not found."""
    parts = text.split(sep)
    if len(parts) <= 1:
        return None

    result: list[str] = []
    buffer = ""
    for part in parts:
        candidate = f"{buffer}{sep}{part}".strip() if buffer else part
        if _approx_tokens(candidate) > chunk_size:
            if buffer:
                result.extend(_recursive_split(buffer, chunk_size, overlap))
            buffer = part
        else:
            buffer = candidate
    if buffer:
        result.extend(_recursive_split(buffer, chunk_size, overlap))
    return result


def _recursive_split(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split on paragraph → sentence → word boundaries."""
    if _approx_tokens(text) <= chunk_size:
        return [text] if text.strip() else []

    for sep in ("\n\n", "\n", ". ", " "):
        result = _split_by_sep(text, sep, chunk_size, overlap)
        if result is not None:
            return result

    return [text[: chunk_size * 4]]


# ── Stage 4: Semantic merging ─────────────────────────────────────────────────

_SEMANTIC_MERGE_MIN_CHUNKS = 12  # skip extra embedding pass for small docs


def _semantic_merge(chunks: list[str], threshold: float) -> list[str]:
    if len(chunks) <= 1:
        return chunks

    # Skip semantic merge for small batches — saves a full embedding pass
    if len(chunks) < _SEMANTIC_MERGE_MIN_CHUNKS:
        return chunks

    from app.rag.embeddings import embed_texts  # lazy — avoids circular import

    vectors = embed_texts(chunks)
    merged: list[str] = []
    buffer = chunks[0]
    prev_vec = vectors[0]

    for i in range(1, len(chunks)):
        vec = vectors[i]
        cosine = sum(a * b for a, b in zip(prev_vec, vec))
        if cosine >= threshold:
            buffer = f"{buffer}\n{chunks[i]}"
        else:
            merged.append(buffer)
            buffer = chunks[i]
        prev_vec = vec

    merged.append(buffer)
    return merged


# ── Chunk assembly ────────────────────────────────────────────────────────────

def _assemble(
    raw_chunks: list[tuple[str, str]],
    source_meta: dict,
    threshold: float,
    page_number: int = 0,
) -> list[Chunk]:
    if not raw_chunks:
        return []

    section_names = [s for s, _ in raw_chunks]
    texts = [t for _, t in raw_chunks]
    merged = _semantic_merge(texts, threshold)

    ingested_at = int(time.time())
    result: list[Chunk] = []
    char_offset = 0

    for idx, chunk_text in enumerate(merged):
        section = section_names[idx] if idx < len(section_names) else "Document"
        result.append(
            Chunk(
                text=chunk_text,
                meta={
                    **source_meta,
                    "chunk_index": idx,
                    "section_name": section,
                    "page_number": source_meta.get("page_number", page_number),
                    "token_count": _approx_tokens(chunk_text),
                    "char_offset_start": char_offset,
                    "ingested_at": ingested_at,
                },
            )
        )
        char_offset += len(chunk_text)

    return result


# ── Shared section dispatch ───────────────────────────────────────────────────

def _sections_to_raw(text: str, chunk_size: int, overlap: int) -> list[tuple[str, str]]:
    """Convert structure-split sections into (section_name, chunk_text) pairs."""
    raw: list[tuple[str, str]] = []
    for section_name, section_text in _structure_split(text):
        tc = _approx_tokens(section_text)
        if tc <= chunk_size:
            raw.append((section_name, _clean(section_text)))
        elif tc <= chunk_size * 3:
            for c in _sliding_window(section_text, chunk_size, overlap):
                raw.append((section_name, c))
        else:
            for c in _recursive_split(section_text, chunk_size, overlap):
                raw.append((section_name, c))
    return raw


# ── Main entry points ─────────────────────────────────────────────────────────

def build_chunks(text: str, source_meta: dict) -> list[Chunk]:
    """Build chunks from a single text blob (non-PDF or whole-document path)."""
    settings = get_settings()
    raw = _sections_to_raw(text, settings.chunk_size, settings.chunk_overlap)
    return _assemble(raw, source_meta, settings.semantic_merge_threshold)


def build_chunks_from_pages(
    pages: list[tuple[int, str]],
    source_meta: dict,
) -> list[Chunk]:
    """
    Build chunks from page-level text (PDF path).
    Each page is chunked independently so page_number metadata is exact.
    """
    settings = get_settings()
    chunk_size = settings.chunk_size
    overlap = settings.chunk_overlap
    threshold = settings.semantic_merge_threshold

    all_chunks: list[Chunk] = []
    for page_num, page_text in pages:
        if not page_text.strip():
            continue
        raw = _sections_to_raw(page_text, chunk_size, overlap)
        page_meta = {**source_meta, "page_number": page_num}
        all_chunks.extend(_assemble(raw, page_meta, threshold, page_number=page_num))

    for i, chunk in enumerate(all_chunks):
        chunk.meta["chunk_index"] = i

    return all_chunks
