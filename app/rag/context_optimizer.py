# #This code runs AFTER retrieval/reranking.

# It does NOT:

# generate embeddings
# perform vector search
# perform indexing

# Instead, it optimizes already retrieved chunks before prompt generation.
from __future__ import annotations

import tiktoken

from app.core.config import get_settings

_enc = tiktoken.get_encoding("cl100k_base")


def _token_count(text: str) -> int:
    return len(_enc.encode(text))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _deduplicate(chunks: list[dict], sim_threshold: float = 0.85) -> list[dict]:
    """Remove near-duplicate chunks based on token overlap (Jaccard)."""
    seen: list[set[str]] = []
    result: list[dict] = []

    for chunk in chunks:
        words = set(chunk["content"].lower().split())
        if any(_jaccard(words, existing) >= sim_threshold for existing in seen):
            continue
        seen.append(words)
        result.append(chunk)

    return result


def _mmr_select(chunks: list[dict], lambda_: float = 0.7) -> list[dict]:
    """Re-order chunks via Maximal Marginal Relevance: balance relevance and diversity.

    When scores are tied (e.g. all 0.0 from a vague multi-file query), break
    ties by preferring chunks from files not yet represented — this ensures
    every uploaded file contributes to the final answer.
    """
    if len(chunks) <= 2:
        return chunks

    pool = [{"chunk": c, "words": set(c["content"].lower().split())} for c in chunks]
    selected: list[dict] = []
    selected_files: set[str] = set()

    while pool:
        if not selected:
            selected.append(pool.pop(0))
            selected_files.add(pool[0]["chunk"].get("filename", "") if pool else "")
            continue

        best_score = -float("inf")
        best_idx = 0
        for i, item in enumerate(pool):
            relevance = item["chunk"].get("rerank_score", item["chunk"].get("fused_score", 0.0))
            max_sim = max(_jaccard(item["words"], s["words"]) for s in selected)
            score = lambda_ * relevance - (1 - lambda_) * max_sim
            # Boost chunks from files not yet in selected so every file gets a voice
            fname = item["chunk"].get("filename", "")
            if fname and fname not in selected_files:
                score += 0.05
            if score > best_score:
                best_score = score
                best_idx = i

        chosen = pool.pop(best_idx)
        selected.append(chosen)
        selected_files.add(chosen["chunk"].get("filename", ""))

    return [s["chunk"] for s in selected]


def _extract_relevant_segment(content: str, query_words: set[str], window: int = 5) -> str:
    """Extract the most query-relevant sentence window from a chunk."""
    sentences = [s.strip() for s in content.replace("\n", " ").split(". ") if s.strip()]
    if len(sentences) <= 3:
        return content

    best_idx = 0
    best_score = -1
    for i, sent in enumerate(sentences):
        score = sum(1 for w in sent.lower().split() if w in query_words)
        if score > best_score:
            best_score = score
            best_idx = i

    start = max(0, best_idx - window)
    end = min(len(sentences), best_idx + window + 1)
    return ". ".join(sentences[start:end])


def optimize_context(query: str, chunks: list[dict]) -> list[dict]:
    settings = get_settings()
    budget = settings.context_token_budget

    deduped = _deduplicate(chunks)
    diversified = _mmr_select(deduped)
    query_words = set(query.lower().split())

    optimized: list[dict] = []
    used_tokens = _token_count(query)

    for chunk in diversified:
        # Use the FULL chunk content first — preserves depth and accuracy
        full_content = chunk["content"]
        full_tokens = _token_count(full_content)

        if used_tokens + full_tokens <= budget:
            optimized.append({**chunk, "content": full_content})
            used_tokens += full_tokens
        else:
            # Over budget: extract the most relevant sentence window
            remaining = budget - used_tokens
            if remaining < 80:
                break
            segment = _extract_relevant_segment(full_content, query_words)
            seg_tokens = _token_count(segment)
            if seg_tokens > remaining:
                words = segment.split()
                segment = " ".join(words[: remaining * 3 // 4])
            optimized.append({**chunk, "content": segment})
            break  # no more budget left after trimming

    return optimized
