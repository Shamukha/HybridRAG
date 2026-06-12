from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import Any, AsyncIterator, TypedDict
from urllib.parse import parse_qs, unquote, urlparse

from langgraph.graph import END, StateGraph

from app.rag.context_optimizer import optimize_context
from app.rag.query_enhancer import enhance_query
from app.rag.reranker import rerank
from app.rag.retrieval import hybrid_retrieve
from app.rag.semantic_cache import cache_lookup, cache_store
from app.services.intent_service import Intent, classify, needs_doc_context
from app.services.llm_service import render_analytics_prompt, render_prompt, stream_llm
from app.services.suggestions_service import generate_suggestions

_SUGGESTIONS_TIMEOUT = 3.0
_NO_SOURCE_BANNER = "**No document source found.** Answering from general knowledge.\n\n"
_PENDING_DOCS_BANNER = (
    "**Your uploaded document is still being processed.** "
    "Please retry in a few seconds for a document-grounded answer.\n\n"
)
_DOC_NO_MATCH_BANNER = (
    "**No relevant content found in your uploaded documents.** "
    "Answering from general knowledge.\n\n"
)

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://[^\s]+", re.I)
_URL_ONLY_RE = re.compile(r"^\s*https?://[^\s]+\s*$", re.I)  # message IS a bare URL
_MULTI_NL = re.compile(r"\n{3,}")
_REFERENTIAL_RE = re.compile(
    r"\b(it|this|that|them|those|these|uploaded file|the file|the document|above)\b", re.I
)
_URL_MAX_CHUNKS = 40
_URL_CHUNK_SIZE = 4500
_URL_CHUNK_OVERLAP = 600

_NOISE_TAGS = [
    "script", "style", "noscript", "nav", "footer", "header",
    "aside", "figure", "figcaption", "form", "button",
]
_CONTENT_IDS = re.compile(r"\b(content|main|article|body|post|entry|text)\b", re.I)
_CONTENT_CLASSES = re.compile(r"\b(content|main|article|post|entry|text|mw-parser-output)\b", re.I)


def _unwrap_redirect_url(raw_url: str) -> str:
    """
    Normalize tracking/redirect URLs to the final canonical URL when possible.
    Handles common patterns like Bing /ck/a links with encoded target in query param `u`.
    """
    try:
        parsed = urlparse(raw_url)
        host = parsed.netloc.lower()
        qs = parse_qs(parsed.query)

        # Bing redirect: /ck/a?...&u=a1<base64url(target)>
        if "bing.com" in host and "/ck/a" in parsed.path:
            u = (qs.get("u") or [""])[0]
            if u.startswith("a1"):
                payload = u[2:]
                # URL-safe base64 with optional missing padding.
                padded = payload + ("=" * ((4 - len(payload) % 4) % 4))
                decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="ignore")
                if decoded.startswith(("http://", "https://")):
                    return decoded
            # fallback direct decode if it's a plain encoded URL
            if u:
                decoded_u = unquote(u)
                if decoded_u.startswith(("http://", "https://")):
                    return decoded_u

        # Generic redirect params
        for key in ("url", "target", "dest", "destination", "redirect", "redirect_url", "r"):
            val = (qs.get(key) or [""])[0]
            if not val:
                continue
            decoded = unquote(val)
            if decoded.startswith(("http://", "https://")):
                return decoded
    except Exception:
        pass
    return raw_url


def _bs_extract_text(html: str) -> str:
    """Extract complete structured plain text from raw HTML — no content is skipped."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    main = (
        soup.find("main")
        or soup.find("article")
        or soup.find(id=_CONTENT_IDS)
        or soup.find(class_=_CONTENT_CLASSES)
        or soup.body
        or soup
    )

    lines: list[str] = []
    seen: set[str] = set()

    for elem in main.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote",
         "td", "th", "dt", "dd", "caption", "figcaption", "summary"]
    ):
        text = elem.get_text(" ", strip=True)
        if len(text) < 3:
            continue
        key = " ".join(text.lower().split())[:200]
        if key in seen:
            continue
        seen.add(key)

        tag_name = elem.name
        if tag_name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            lines.append("\n" + "#" * int(tag_name[1]) + " " + text)
        elif tag_name in ("pre", "blockquote"):
            lines.append("\n```\n" + text + "\n```")
        elif tag_name == "li":
            lines.append("- " + text)
        else:
            lines.append(text)

    text = _MULTI_NL.sub("\n\n", "\n".join(lines)).strip()
    if len(text) < 1200 and soup.body:
        fallback = "\n".join(
            line.strip() for line in soup.body.get_text("\n").splitlines() if line.strip()
        )
        if len(fallback) > len(text):
            text = fallback
    return text


def _split_into_chunks(text: str, url: str) -> list[dict]:
    """Slice text into overlapping chunks, each tagged as a URL chunk."""
    chunks: list[dict] = []
    pos = 0
    idx = 0
    while pos < len(text) and idx < _URL_MAX_CHUNKS:
        chunk_text = text[pos: pos + _URL_CHUNK_SIZE]
        chunks.append({
            "chunk_id": f"url-{idx}",
            "document_id": 0,
            "filename": url,
            "section_name": "Web Content",
            "page_number": idx,
            "content": chunk_text,
            "fused_score": 1.0,
            "rerank_score": 1.0,
        })
        pos += _URL_CHUNK_SIZE - _URL_CHUNK_OVERLAP
        idx += 1
    return chunks


async def _fetch_url_chunks(url: str) -> list[dict]:
    """Fetch a URL, extract structured text, and return it as multiple RAG chunks."""
    try:
        import httpx

        final_url = _unwrap_redirect_url(url)
        async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
            resp = await client.get(final_url, headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
            })
            if resp.status_code == 403:
                # Fallback proxy that often returns readable content for anti-bot pages.
                proxy_url = f"https://r.jina.ai/http://{final_url.removeprefix('https://').removeprefix('http://')}"
                proxy = await client.get(proxy_url, headers={"User-Agent": "Mozilla/5.0"})
                proxy.raise_for_status()
                text = proxy.text.strip()
                chunks = _split_into_chunks(text, final_url)
                logger.info("[URL_FETCH] proxy fallback %s → %d chars → %d chunks", final_url, len(text), len(chunks))
                return chunks

            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")

            if "html" in content_type:
                text = _bs_extract_text(resp.text)
            elif "text" in content_type or "json" in content_type:
                text = resp.text.strip()
            else:
                logger.info("[URL_FETCH] unsupported content-type %s for %s", content_type, url)
                return []

        if not text:
            return []

        chunks = _split_into_chunks(text, final_url)
        logger.info("[URL_FETCH] %s (from %s) → %d chars → %d chunks", final_url, url, len(text), len(chunks))
        return chunks

    except Exception as exc:
        logger.warning("[URL_FETCH] failed for %s: %s", url, exc)
        return []


class RetrievalState(TypedDict, total=False):
    query: str
    retrieval_query: str
    user_id: int
    user_role: str
    thread_id: str
    thread_doc_ids: list[int]
    memory_messages: list[dict]
    thread_docs_meta: list[dict]
    has_attachment: bool
    has_url_cache: bool
    is_url_only: bool
    rewritten_query: str
    query_embedding: list[float]
    candidates: list[dict]
    reranked: list[dict]
    chunks: list[dict]
    # Partition routing — {document_id: partition_name}, built from thread_docs_meta.
    # Values are "u_{uid}" for personal docs or "team_{tid}" for team docs.
    # Lets _retrieve_step tell Milvus exactly which partitions to search.
    doc_partition_map: dict[int, str]


async def run_rag_pipeline(
    query: str,
    user_id: int,
    user_role: str,
    thread_id: str,
    thread_doc_ids: list[int] | None,
    memory_messages: list[dict],
    project_instructions: str | None = None,
    pending_doc_count: int = 0,
    thread_docs_meta: list[dict] | None = None,
    has_attachment: bool = False,
    has_url_cache: bool = False,
    is_url_only: bool = False,
    pre_embedding: tuple[str, list[float]] | None = None,
) -> tuple[AsyncIterator[str], list[dict], list[str]]:
    """
    Full RAG pipeline with strict per-thread isolation.

    - Semantic cache is scoped to (user_id, thread_id) — no cross-thread hits.
    - Retrieval cache is scoped to (user_id, thread_id, doc_ids) — same.
    - Milvus search is filtered to this thread's documents via extra_doc_ids.
    - has_url_cache: True when the thread has cached URL content in Redis;
      _retrieve_step will combine Milvus + URL-cache results.
    - When no relevant context is found, streams a 'No document source found' banner
      before the general-knowledge LLM answer.

    Returns (token_stream, final_chunks, suggestions).
    """
    intent = classify(query)
    logger.info("[INTENT] thread=%s query=%r intent=%s", thread_id, query, intent.value)

    if intent == Intent.CASUAL:
        return _run_casual(query, memory_messages, project_instructions)

    # Per-thread semantic cache — skip when thread has docs or URL cache.
    if not thread_doc_ids and not has_url_cache:
        cached = cache_lookup(query, user_id, thread_id)
        if cached:
            logger.info("[CACHE] thread=%s hit", thread_id)
            async def _cached_stream():
                yield cached["answer"]
            return _cached_stream(), cached.get("chunks", []), cached.get("suggestions", [])

    # ── RAG pipeline: enhance → file-select → retrieve (Milvus + URL cache) → rerank → optimize
    chunks = await _run_retrieval_pipeline(
        query=query,
        user_id=user_id,
        user_role=user_role,
        thread_id=thread_id,
        thread_doc_ids=thread_doc_ids,
        memory_messages=memory_messages,
        thread_docs_meta=thread_docs_meta,
        has_attachment=has_attachment,
        has_url_cache=has_url_cache,
        is_url_only=is_url_only,
        pre_embedding=pre_embedding,
    )

    return _build_rag_response(
        query=query,
        chunks=chunks,
        intent=intent,
        thread_id=thread_id,
        thread_doc_ids=thread_doc_ids,
        pending_doc_count=pending_doc_count,
        memory_messages=memory_messages,
        project_instructions=project_instructions,
        user_id=user_id,
    )


# ── Sub-pipeline helpers (extracted to reduce cognitive complexity) ────────────

def _run_casual(
    query: str,
    memory_messages: list[dict],
    project_instructions: str | None,
) -> tuple[AsyncIterator[str], list[dict], list[str]]:
    prompt = render_prompt(
        question=query, chunks=[], memory_messages=memory_messages,
        intent="casual", project_instructions=project_instructions,
    )
    token_stream = stream_llm(prompt)

    async def _stream() -> AsyncIterator[str]:
        async for token in token_stream:
            yield token

    return _stream(), [], []


async def _run_retrieval_pipeline(
    query: str,
    user_id: int,
    user_role: str,
    thread_id: str,
    thread_doc_ids: list[int] | None,
    memory_messages: list[dict],
    thread_docs_meta: list[dict] | None,
    has_attachment: bool,
    has_url_cache: bool = False,
    is_url_only: bool = False,
    pre_embedding: tuple[str, list[float]] | None = None,
) -> list[dict]:
    """Run query-enhance → file-select → retrieve → rerank → optimize. Returns final chunks."""
    retrieval_query = _build_retrieval_query(query, memory_messages)

    # Build doc→partition map from thread_docs_meta — values are "u_{uid}" for personal
    # docs or "team_{tid}" for team docs, already resolved by rag_service.
    doc_partition_map: dict[int, str] = {
        m["id"]: m["milvus_partition"]
        for m in (thread_docs_meta or [])
        if "milvus_partition" in m
    }

    state: RetrievalState = {
        "query": query,
        "retrieval_query": retrieval_query,
        "user_id": user_id,
        "user_role": user_role,
        "thread_id": thread_id,
        "thread_doc_ids": thread_doc_ids or [],
        "memory_messages": memory_messages,
        "thread_docs_meta": thread_docs_meta or [],
        "has_attachment": has_attachment,
        "has_url_cache": has_url_cache,
        "is_url_only": is_url_only,
        "candidates": [],
        "reranked": [],
        "chunks": [],
        "doc_partition_map": doc_partition_map,
    }
    # Inject pre-computed embedding so _query_enhance_step skips the LLM calls
    if pre_embedding is not None:
        state["rewritten_query"] = pre_embedding[0]
        state["query_embedding"] = pre_embedding[1]
    result = await _retrieval_graph.ainvoke(state)
    return result.get("chunks", [])


def _build_retrieval_query(query: str, memory_messages: list[dict]) -> str:
    """Expand referential follow-ups with the previous user turn for better recall."""
    if not _REFERENTIAL_RE.search(query):
        return query
    for msg in reversed(memory_messages):
        if msg.get("role") == "user":
            prev = (msg.get("content") or "").strip()
            if prev and prev.lower() != query.strip().lower():
                return f"{query}\n\nContext from previous user request: {prev}"
    return query


def _build_rag_response(
    query: str,
    chunks: list[dict],
    intent: Intent,
    thread_id: str,
    thread_doc_ids: list[int] | None,
    pending_doc_count: int,
    memory_messages: list[dict],
    project_instructions: str | None,
    user_id: int,
) -> tuple[AsyncIterator[str], list[dict], list[str]]:
    import json

    no_source = not chunks
    effective_intent = intent.value
    no_source_banner = _NO_SOURCE_BANNER

    if no_source:
        has_thread_docs = bool(thread_doc_ids)
        is_pending = pending_doc_count > 0
        user_wants_doc = needs_doc_context(query) or bool(_REFERENTIAL_RE.search(query))

        if has_thread_docs and is_pending and user_wants_doc:
            logger.info(
                "[INTENT] thread=%s no chunks — docs still processing",
                thread_id,
            )
            async def _pending_stream() -> AsyncIterator[str]:
                yield _PENDING_DOCS_BANNER
            return _pending_stream(), [], []

        if has_thread_docs and not is_pending:
            no_source_banner = _DOC_NO_MATCH_BANNER

        effective_intent = "openqa"
        logger.info("[INTENT] thread=%s no chunks — general-knowledge fallback", thread_id)

    prompt = render_prompt(
        question=query, chunks=chunks, memory_messages=memory_messages,
        intent=effective_intent, project_instructions=project_instructions,
    )
    token_stream = stream_llm(prompt)

    async def _caching_stream() -> AsyncIterator[str]:
        full_answer: list[str] = []
        if no_source:
            yield no_source_banner
            full_answer.append(no_source_banner)
        async for token in token_stream:
            full_answer.append(token)
            yield token
        answer = "".join(full_answer)
        sugg_task = asyncio.create_task(generate_suggestions(query, answer, chunks))
        if not no_source:
            cache_store(query, {"answer": answer, "chunks": chunks}, user_id, thread_id)
        try:
            suggestions = await asyncio.wait_for(sugg_task, timeout=_SUGGESTIONS_TIMEOUT)
            if suggestions:
                yield f"\n[SUGGESTIONS]:{json.dumps(suggestions)}"
        except Exception:
            sugg_task.cancel()

    return _caching_stream(), chunks, []


# ── Langgraph Pipeline (Nodes) step implementations ─────────────────────────────────────────────

async def _query_enhance_step(state: dict) -> dict:
    # Skip if embedding was pre-computed in rag_service (overlapped with DB I/O)
    if state.get("query_embedding") is not None:
        if not state.get("rewritten_query"):
            return {**state, "rewritten_query": state["query"]}
        return state
    rewritten, embedding = await enhance_query(state.get("retrieval_query") or state["query"])
    logger.info("[QUERY] thread=%s original=%r rewritten=%r",
                state["thread_id"], state["query"], rewritten)
    return {**state, "rewritten_query": rewritten, "query_embedding": embedding}


def _file_select_step(state: dict) -> dict:
    """
    Narrow thread_doc_ids to the file(s) that best match this query.
    Skipped when:
      - User just uploaded a file (already scoped).
      - Thread has ≤1 doc.
      - Query is a bare URL (user wants URL content, not uploaded-doc matching).
    """
    doc_ids: list[int] = state.get("thread_doc_ids") or []
    docs_meta: list[dict] = state.get("thread_docs_meta") or []
    is_url_only: bool = state.get("is_url_only", False)

    if state.get("has_attachment") or len(doc_ids) <= 1 or is_url_only:
        if is_url_only:
            logger.info("[FILE_SELECT:SKIP] url_only → skipping file selection, using URL cache only")
        return state

    from app.rag.file_selector import select_retrieval_files

    selected = select_retrieval_files(
        query=state["query"],
        query_embedding=state["query_embedding"],
        docs_meta=docs_meta,
    )
    logger.info(
        "[FILE_SELECT] thread=%s query=%r selected_doc_ids=%s",
        state["thread_id"], state["query"], selected,
    )
    return {**state, "thread_doc_ids": selected}


def _retrieve_step(state: dict) -> dict:
    thread_id = state.get("thread_id", "")
    has_url_cache = state.get("has_url_cache", False)
    is_url_only: bool = state.get("is_url_only", False)

    logger.info(
        "[RETRIEVAL:START] thread=%s query=%r url_cache=%s url_only=%s doc_ids=%s",
        thread_id, state["query"][:80], has_url_cache, is_url_only,
        state.get("thread_doc_ids"),
    )

    # ── URL cache retrieval (live web content) ────────────────────────────────
    url_candidates: list[dict] = []
    if has_url_cache:
        try:
            from app.core.config import get_settings
            from app.services.url_ingestion_service import search_url_chunks
            url_candidates = search_url_chunks(
                thread_id=thread_id,
                query_embedding=state["query_embedding"],
                top_k=get_settings().retrieval_top_k,
            )
            logger.info("[RETRIEVAL:URL:SUCCESS] thread=%s chunks=%d", thread_id, len(url_candidates))
        except Exception as exc:
            logger.error(
                "[RETRIEVAL:URL:ERROR] thread=%s failed: %s (type: %s)",
                thread_id, exc, type(exc).__name__, exc_info=True
            )
            url_candidates = []

    # ── Milvus retrieval (indexed files) ──────────────────────────────────────
    # Skip Milvus when query originated from a bare URL — user wants that page's
    # content only, not from unrelated uploaded documents in the thread.
    milvus_candidates: list[dict] = []
    if not is_url_only:
        # ── Partition pruning ─────────────────────────────────────────────────
        # Use the precomputed doc→partition map (values: "u_{uid}" or "team_{tid}").
        # Only enable partition-scoped search when every thread doc has a known
        # partition; a partial map would silently miss docs with unknown partitions.
        thread_doc_ids_for_partition: list[int] = state.get("thread_doc_ids") or []
        doc_partition_map: dict[int, str] = state.get("doc_partition_map") or {}
        partition_names: list[str] | None = None

        if thread_doc_ids_for_partition and doc_partition_map:
            missing = [d for d in thread_doc_ids_for_partition if d not in doc_partition_map]
            if not missing:
                # All docs have a known partition — search only those.
                partition_names = list({doc_partition_map[d] for d in thread_doc_ids_for_partition})
                logger.info(
                    "[RETRIEVAL:PARTITION] thread=%s → partitions=%s",
                    thread_id, partition_names,
                )
            else:
                logger.debug(
                    "[RETRIEVAL:PARTITION:FALLBACK] thread=%s missing partition for doc_ids=%s → full scan",
                    thread_id, missing,
                )

        try:
            logger.debug("[RETRIEVAL:MILVUS:CALL] thread=%s calling hybrid_retrieve", thread_id)
            milvus_candidates = hybrid_retrieve(
                query=state["rewritten_query"],
                query_embedding=state["query_embedding"],
                user_id=state["user_id"],
                user_role=state["user_role"],
                thread_doc_ids=state.get("thread_doc_ids"),
                thread_id=thread_id,
                partition_names=partition_names,
            )
            logger.info(
                "[RETRIEVAL:MILVUS:SUCCESS] thread=%s chunks=%d",
                thread_id, len(milvus_candidates),
            )
        except Exception as exc:
            logger.error(
                "[RETRIEVAL:MILVUS:ERROR] thread=%s error: %s (type: %s) — returning empty",
                thread_id, exc, type(exc).__name__, exc_info=True
            )
            milvus_candidates = []
    else:
        logger.info("[RETRIEVAL:MILVUS:SKIP] thread=%s is_url_only → skipping Milvus search", thread_id)

    # URL chunks come first so the reranker sees them alongside Milvus chunks.
    candidates = url_candidates + milvus_candidates

    logger.info(
        "[RETRIEVAL:COMPLETE] thread=%s query=%r url=%d milvus=%d total=%d",
        thread_id, state["query"][:80],
        len(url_candidates), len(milvus_candidates), len(candidates),
    )
    return {**state, "candidates": candidates}


def _rerank_step(state: dict) -> dict:
    from app.core.config import get_settings
    top_k = get_settings().retrieval_top_k
    reranked = rerank(
        query=state["rewritten_query"],
        candidates=state["candidates"],
        top_k=top_k,
    )

    # Multi-file diversity guarantee: when the reranker's top-k is dominated
    # by one file (common with vague "what do these files explain?" queries
    # where all scores collapse to ~0), inject the best chunk from each
    # unrepresented unique filename so every uploaded file gets a voice.
    all_candidates: list[dict] = state.get("candidates") or []
    if all_candidates:
        represented = {c.get("filename", "") for c in reranked}
        all_filenames = {c.get("filename", "") for c in all_candidates if c.get("filename")}
        missing_files = all_filenames - represented
        for fname in missing_files:
            file_chunks = [c for c in all_candidates if c.get("filename") == fname]
            if file_chunks:
                best = max(file_chunks, key=lambda x: x.get("fused_score", 0.0))
                reranked.append({**best, "rerank_score": best.get("fused_score", 0.0)})
        if missing_files:
            reranked.sort(key=lambda x: x.get("rerank_score", 0.0), reverse=True)
            logger.info(
                "[RERANK:DIVERSITY] thread=%s injected chunks for missing files: %s",
                state["thread_id"], sorted(missing_files),
            )

    logger.info(
        "[RERANK] thread=%s top_%d chunks: %s",
        state["thread_id"],
        len(reranked),
        [{"file": c.get("filename", "?"), "score": round(c.get("rerank_score", 0.0), 4)}
         for c in reranked[:8]],
    )
    return {**state, "reranked": reranked}


def _optimize_step(state: dict) -> dict:
    optimized = optimize_context(state["query"], state["reranked"])
    logger.info("[CONTEXT] thread=%s final_chunks=%d", state["thread_id"], len(optimized))
    return {**state, "chunks": optimized}


def _build_retrieval_graph() -> Any:
    g = StateGraph(RetrievalState)
    g.add_node("query_enhance", _query_enhance_step)
    g.add_node("file_select", _file_select_step)
    g.add_node("retrieve", _retrieve_step)
    g.add_node("rerank", _rerank_step)
    g.add_node("optimize", _optimize_step)
    g.set_entry_point("query_enhance")
    g.add_edge("query_enhance", "file_select")
    g.add_edge("file_select", "retrieve")
    g.add_edge("retrieve", "rerank")
    g.add_edge("rerank", "optimize")
    g.add_edge("optimize", END)
    return g.compile()


_retrieval_graph = _build_retrieval_graph()


# ── Analytics pipeline (CSV / Excel) ──────────────────────────────────────────

async def run_analytics_pipeline(
    query: str,
    thread_id: str,
    csv_documents: list[dict],
    memory_messages: list[dict],
    project_instructions: str | None = None,
) -> tuple[AsyncIterator[str], list[dict], list[str]]:
    """
    Deterministic analytics path for CSV / Excel files.

    pandas computes all numbers; the LLM only formats and explains results.
    No cross-thread cache — results are streamed fresh every call.
    """
    from app.services.data_analytics_service import build_analytics_context, load_and_analyze

    logger.info("[ANALYTICS] thread=%s files=%s", thread_id, [d["filename"] for d in csv_documents])

    # Load and compute stats for all CSV files concurrently (max 3)
    tasks = [
        load_and_analyze(d["storage_key"], d["filename"], query)
        for d in csv_documents[:3]
    ]
    results = await asyncio.gather(*tasks)

    valid = [(fname, stats) for fname, stats in results if stats]
    if not valid:
        # No usable data — stream a clear failure message
        async def _no_data():
            yield "**Could not read the data file.** The file may be empty or in an unsupported format."
        return _no_data(), [], []

    analytics_context = build_analytics_context(valid)
    prompt = render_analytics_prompt(
        question=query,
        analytics_context=analytics_context,
        memory_messages=memory_messages,
        project_instructions=project_instructions,
    )

    token_stream = stream_llm(prompt)

    # Build citation-style chunks pointing to the source files
    citation_chunks = [
        {
            "document_id": next(
                (d["document_id"] for d in csv_documents if d["filename"] == fname), 0
            ),
            "filename": fname,
            "section_name": "Analytics",
            "page_number": 0,
            "content": "Pre-computed analytics data",
            "fused_score": 1.0,
            "rerank_score": 1.0,
        }
        for fname, _ in valid
    ]

    async def _analytics_stream() -> AsyncIterator[str]:
        async for token in token_stream:
            yield token

    return _analytics_stream(), citation_chunks, []
