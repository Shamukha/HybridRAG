from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any, AsyncIterator, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, Message, TeamDocument, Thread, ThreadDocument
from app.repositories import message_repo, thread_repo
from app.schemas.chat import Citation
from app.services.data_analytics_service import is_data_file
from app.services.intent_service import Intent, classify
from app.services.metrics_service import log_query
from app.services.orchestration_service import _URL_ONLY_RE, _URL_RE, _unwrap_redirect_url, run_analytics_pipeline, run_rag_pipeline
from app.services.project_summary_service import maybe_refresh_project_summary
from app.services.summary_service import maybe_refresh_summary


_MIN_CITE_SCORE = 0.0
_ATTACHMENT_READY_WAIT_SEC = 20.0
_ATTACHMENT_READY_POLL_SEC = 1.0

# Queries that ask for the full page content rather than a specific answer.
_COMPREHENSIVE_RE = re.compile(
    r"\b(tell me everything|explain (all|everything)|give me (all|everything)|"
    r"full (summary|overview|explanation|analysis|details)|"
    r"summarize (everything|all|the (whole|entire|full))|all information|"
    r"complete (overview|guide|analysis)|everything about|cover all|"
    r"detailed (explanation|analysis|breakdown|walkthrough))\b",
    re.I,
)


def _build_citations(chunks: list[dict], query: str = "") -> list[Citation]:
    """
    Return citations only for genuinely relevant chunks.
    - Skip chunks below the confidence threshold.
    - Deduplicate per document — keep the highest-scoring chunk per doc.
    - If the query names a specific file, only cite that file.
    """
    query_lower = query.lower()

    best: dict[int, dict] = {}
    for c in chunks:
        score = float(c.get("rerank_score", c.get("fused_score", 0.0)))
        doc_id = c.get("document_id", 0)
        filename = c.get("filename") or c.get("source_url", "")
        if not filename or score < _MIN_CITE_SCORE:
            continue
        dedupe_key = doc_id if doc_id else hash(filename)
        if dedupe_key not in best or score > float(
            best[dedupe_key].get("rerank_score", best[dedupe_key].get("fused_score", 0.0))
        ):
            best[dedupe_key] = c

    candidates = sorted(
        best.values(),
        key=lambda x: float(x.get("rerank_score", x.get("fused_score", 0.0))),
        reverse=True,
    )

    # Restrict to explicitly named file if user referenced one
    named = [
        c for c in candidates
        if c.get("filename", "").lower() in query_lower
        or any(
            part in query_lower
            for part in c.get("filename", "").lower().replace("_", " ").split(".")[:1]
        )
    ]
    if named:
        candidates = named

    result: list[Citation] = []
    for c in candidates:
        doc_id = c.get("document_id", 0)
        score = float(c.get("rerank_score", c.get("fused_score", 0.0)))
        result.append(Citation(
            document_id=doc_id,
            filename=c.get("filename", ""),
            chunk_id=c.get("chunk_id", ""),
            snippet=c.get("content", "")[:220],
            score=score,
        ))

    return result


async def _refresh_summaries(session: AsyncSession, thread: Thread) -> None:
    try:
        await maybe_refresh_summary(session, thread)
        await session.commit()
    except Exception:
        pass
    if thread.project_id:
        try:
            from app.db.models import Project
            project = await session.get(Project, thread.project_id)
            if project:
                await maybe_refresh_project_summary(session, project)
                await session.commit()
        except Exception:
            pass


async def _load_thread_documents(session: AsyncSession, thread_id: str) -> list[Document]:
    rows = await session.execute(
        select(Document)
        .join(ThreadDocument, ThreadDocument.document_id == Document.id)
        .where(ThreadDocument.thread_id == thread_id)
    )
    return list(rows.scalars().all())


async def _await_attached_documents_ready(
    session: AsyncSession,
    thread_id: str,
    attachments: list[dict] | None,
) -> list[Document]:
    if not attachments:
        return await _load_thread_documents(session, thread_id)

    names = {str(a.get("name", "")).strip() for a in attachments if a.get("name")}
    if not names:
        return await _load_thread_documents(session, thread_id)

    deadline = time.monotonic() + _ATTACHMENT_READY_WAIT_SEC
    latest_docs: list[Document] = []
    while True:
        latest_docs = await _load_thread_documents(session, thread_id)
        target_docs = [d for d in latest_docs if d.filename in names]
        if not target_docs:
            return latest_docs

        statuses = {d.status for d in target_docs}
        if statuses.issubset({"ready", "failed"}):
            return latest_docs

        if time.monotonic() >= deadline:
            return latest_docs
        await asyncio.sleep(_ATTACHMENT_READY_POLL_SEC)


async def _persist_after_stream(
    session: AsyncSession,
    thread_id: str,
    user_id: int,
    question: str,
    full_answer: str,
    citations: list[Citation],
    chunks: list[dict],
    elapsed_ms: float,
) -> None:
    session.add(Message(
        thread_id=thread_id,
        user_id=None,
        role="assistant",
        content=full_answer,
        citations_json=[c.model_dump() for c in citations],
    ))
    thread = await thread_repo.get_by_id(session, thread_id)
    if thread:
        thread.updated_at = datetime.now(timezone.utc)
        if thread.title == "New Chat":
            thread.title = question[:80]
        thread.message_count = (thread.message_count or 0) + 2
    await log_query(
        session=session,
        user_id=user_id,
        thread_id=thread_id,
        latency_ms=elapsed_ms,
        prompt_tokens=max(len(question.split()), 1),
        completion_tokens=max(len(full_answer.split()), 1),
        retrieval_count=len(chunks),
    )
    await session.commit()
    if thread:
        await _refresh_summaries(session, thread)


def _active_retrieval_doc_ids(
    attachments: list[dict] | None,
    thread_docs: list[Document],
    thread_doc_ids: list[int],
) -> list[int] | None:
    """Return doc IDs scoped to the files uploaded with this message, or all thread docs."""
    if not attachments:
        return thread_doc_ids or None
    names = {str(a.get("name", "")).strip() for a in attachments if a.get("name")}
    active = [d.id for d in thread_docs if d.filename in names]
    return active if active else (thread_doc_ids or None)


def _apply_restrictions(
    retrieval_doc_ids: list[int] | None, restricted: set[int]
) -> list[int] | None:
    """Subtract per-(user, doc) team restrictions from the retrieval scope."""
    if not retrieval_doc_ids or not restricted:
        return retrieval_doc_ids
    filtered = [d for d in retrieval_doc_ids if d not in restricted]
    return filtered or retrieval_doc_ids  # if all restricted, return original (caller decides)


def _active_csv_docs(
    thread_docs: list[Document],
    retrieval_doc_ids: list[int] | None,
) -> list[dict]:
    """Return ready CSV/Excel docs restricted to the active retrieval scope."""
    allowed = set(retrieval_doc_ids) if retrieval_doc_ids is not None else None
    return [
        {"storage_key": d.storage_key, "filename": d.filename, "document_id": d.id}
        for d in thread_docs
        if is_data_file(d.filename)
        and d.status == "ready"
        and (allowed is None or d.id in allowed)
    ]


async def _load_project_instructions(session: AsyncSession, thread: Thread | None) -> str | None:
    if not thread or not thread.project_id:
        return None
    from app.db.models import Project as ProjectModel
    project = await session.get(ProjectModel, thread.project_id)
    return project.instructions if project and project.instructions else None


async def _run_map_reduce(
    thread_id: str,
    question: str,
    project_instructions: str | None,
) -> tuple[AsyncIterator[str], list[dict]]:
    """Map-reduce all cached URL chunks into a comprehensive answer stream."""
    from app.rag.map_reduce import map_reduce_answer
    from app.services.url_ingestion_service import get_all_url_chunks

    all_chunks = get_all_url_chunks(thread_id)
    # Strip embeddings before passing chunks to the LLM / citations
    clean_chunks = [{k: v for k, v in c.items() if k != "embedding"} for c in all_chunks]

    answer = await map_reduce_answer(clean_chunks, question)
    if project_instructions:
        answer = f"*Project context applied.*\n\n{answer}"

    async def _stream() -> AsyncIterator[str]:
        yield answer

    return _stream(), clean_chunks


def _should_use_analytics(intent: Intent, csv_docs: list, has_attachment: bool, all_thread_docs: list) -> bool:
    if not csv_docs or intent == Intent.CASUAL:
        return False
    # Always use analytics when the user explicitly attached a data file this message.
    if has_attachment:
        return True
    # Also use analytics when ALL thread documents are data files (pure data thread) —
    # the user clearly wants to query the data even without re-attaching.
    all_are_data = bool(all_thread_docs) and all(
        d.filename.lower().endswith((".csv", ".xlsx", ".xls")) for d in all_thread_docs
    )
    return all_are_data


class _RoutingState(TypedDict, total=False):
    question: str
    user_id: int
    user_role: str
    thread_id: str
    analytics_docs: list[dict]
    has_url_cache: bool
    is_url_only: bool
    retrieval_doc_ids: list[int]
    effective_memory: list[dict]
    project_instructions: str
    pending_doc_count: int
    thread_docs_meta: list[dict]
    has_attachment: bool
    pre_embedding: Any
    stream: Any        # AsyncIterator[str] — held as a plain Python object in state
    chunks: list[dict]


def _routing_condition(state: _RoutingState) -> str:
    if state.get("analytics_docs"):
        return "analytics"
    if state.get("has_url_cache") and _COMPREHENSIVE_RE.search(state["question"]):
        return "map_reduce"
    return "rag"


async def _analytics_node(state: _RoutingState) -> dict:
    stream, chunks, _ = await run_analytics_pipeline(
        query=state["question"],
        thread_id=state["thread_id"],
        csv_documents=state["analytics_docs"],
        memory_messages=state.get("effective_memory", []),
        project_instructions=state.get("project_instructions"),
    )
    return {"stream": stream, "chunks": chunks}


async def _map_reduce_node(state: _RoutingState) -> dict:
    stream, chunks = await _run_map_reduce(
        state["thread_id"], state["question"], state.get("project_instructions")
    )
    return {"stream": stream, "chunks": chunks}


async def _rag_node(state: _RoutingState) -> dict:
    stream, chunks, _ = await run_rag_pipeline(
        query=state["question"],
        user_id=state["user_id"],
        user_role=state["user_role"],
        thread_id=state["thread_id"],
        thread_doc_ids=state.get("retrieval_doc_ids"),
        memory_messages=state.get("effective_memory", []),
        project_instructions=state.get("project_instructions"),
        pending_doc_count=state.get("pending_doc_count", 0),
        thread_docs_meta=state.get("thread_docs_meta", []),
        has_attachment=state.get("has_attachment", False),
        has_url_cache=state.get("has_url_cache", False),
        is_url_only=state.get("is_url_only", False),
        pre_embedding=state.get("pre_embedding"),
    )
    return {"stream": stream, "chunks": chunks}


def _build_routing_graph() -> Any:
    g = StateGraph(_RoutingState)
    g.add_node("analytics", _analytics_node)
    g.add_node("map_reduce", _map_reduce_node)
    g.add_node("rag", _rag_node)
    g.add_conditional_edges(START, _routing_condition, {
        "analytics": "analytics",
        "map_reduce": "map_reduce",
        "rag": "rag",
    })
    g.add_edge("analytics", END)
    g.add_edge("map_reduce", END)
    g.add_edge("rag", END)
    return g.compile()


_routing_graph = _build_routing_graph()


async def _route_pipeline(  # noqa: PLR0913
    question: str,
    user_id: int,
    user_role: str,
    thread_id: str,
    analytics_docs: list[dict] | None,
    has_url_cache: bool,
    is_url_only: bool,
    retrieval_doc_ids: list[int] | None,
    effective_memory: list[dict],
    project_instructions: str | None,
    pending_doc_count: int,
    thread_docs_meta: list[dict],
    has_attachment: bool,
    pre_embedding: tuple[str, list[float]] | None,
) -> tuple[AsyncIterator[str], list[dict]]:
    """Route the query to analytics, map-reduce, or standard RAG via LangGraph StateGraph."""
    result = await _routing_graph.ainvoke({
        "question": question,
        "user_id": user_id,
        "user_role": user_role,
        "thread_id": thread_id,
        "analytics_docs": analytics_docs or [],
        "has_url_cache": has_url_cache,
        "is_url_only": is_url_only,
        "retrieval_doc_ids": retrieval_doc_ids or [],
        "effective_memory": effective_memory,
        "project_instructions": project_instructions,
        "pending_doc_count": pending_doc_count,
        "thread_docs_meta": thread_docs_meta,
        "has_attachment": has_attachment,
        "pre_embedding": pre_embedding,
        "chunks": [],
    })
    return result["stream"], result["chunks"]


async def answer_question_stream(
    session: AsyncSession,
    user_id: int,
    user_role: str,
    thread_id: str,
    question: str,
    attachments: list[dict] | None = None,
) -> tuple[AsyncIterator[str], list[Citation]]:
    start = time.perf_counter()

    # Start query enhancement immediately — HyPE/HyDE NVIDIA calls overlap with DB I/O
    # so they add zero wall-clock latency for the common follow-up case.
    from app.rag.query_enhancer import enhance_query as _enhance_query
    _enhance_task = asyncio.create_task(_enhance_query(question))

    # Memory: strictly scoped to this thread only
    recent = await message_repo.list_by_thread(session, thread_id, limit=12)
    memory = [{"role": m.role, "content": m.content} for m in recent]

    # Load thread docs and briefly wait for newly attached files to finish indexing.
    thread_docs = await _await_attached_documents_ready(session, thread_id, attachments)
    thread_doc_ids = [d.id for d in thread_docs]
    pending_doc_count = sum(1 for d in thread_docs if d.status in ("pending", "processing"))

    # Scope retrieval to the file(s) uploaded with this message; fall back to all thread docs.
    has_attachment = bool(attachments)
    retrieval_doc_ids = _active_retrieval_doc_ids(attachments, thread_docs, thread_doc_ids)

    # Subtract any team-level per-(user, doc) restrictions so a manager-applied
    # block takes effect even on threads that already linked the document.
    from app.services.team_service import restricted_doc_ids_for
    restricted = await restricted_doc_ids_for(session, user_id)
    retrieval_doc_ids = _apply_restrictions(retrieval_doc_ids, restricted)

    # When the user uploads a new file, wipe conversation memory passed to the LLM.
    # Previous-file answers in memory cause the model to answer about the old file
    # even when the retrieved chunk is from the new one.
    effective_memory = [] if has_attachment else memory

    # ── URL ingestion ─────────────────────────────────────────────────────────
    # Fetch, embed, and cache ALL URL chunks in Redis so retrieval can use them.
    has_url_cache = False
    url_match = _URL_RE.search(question)
    if url_match:
        from app.services.url_ingestion_service import (
            has_url_cache as _check_cache,
            ingest_url,
        )
        url = _unwrap_redirect_url(url_match.group(0).rstrip(".,;)"))
        has_url_cache = await ingest_url(thread_id, url) or _check_cache(thread_id)
        import logging as _logging
        _logging.getLogger(__name__).info(
            "[URL] thread=%s url=%s has_cache=%s", thread_id, url, has_url_cache
        )
    else:
        # For follow-up questions (no URL in the message), still use any URL
        # content cached from earlier messages in this thread — UNLESS the user
        # just uploaded a new file. When a new attachment is present, retrieval
        # must focus exclusively on that file; mixing in old URL cache content
        # produces wrong answers and misleading citations from a prior URL.
        from app.services.url_ingestion_service import has_url_cache as _check_cache
        has_url_cache = _check_cache(thread_id) and not has_attachment

    # Build doc→team map so team-uploaded docs are routed to team_{team_id} partition.
    # One query for all thread docs; negligible cost for typical thread sizes (1-20 docs).
    from app.rag.vector_store import _team_partition, _user_partition
    active_doc_ids = set(retrieval_doc_ids or thread_doc_ids)
    if active_doc_ids:
        _team_doc_rows = await session.execute(
            select(TeamDocument).where(TeamDocument.document_id.in_(active_doc_ids))
        )
        _doc_team_map: dict[int, str] = {
            row.document_id: row.team_id
            for row in _team_doc_rows.scalars().all()
        }
    else:
        _doc_team_map = {}

    # Lightweight file descriptors forwarded to the pipeline for semantic file
    # selection AND partition routing.
    thread_docs_meta = [
        {
            "id": d.id,
            "filename": d.filename,
            "metadata_json": d.metadata_json,
            "owner_user_id": d.owner_id,
            "milvus_partition": (
                _team_partition(_doc_team_map[d.id])
                if d.id in _doc_team_map
                else _user_partition(d.owner_id)
            ),
        }
        for d in thread_docs
        if d.id in active_doc_ids
    ]

    thread = await session.get(Thread, thread_id)
    project_instructions = await _load_project_instructions(session, thread)

    # ── Query routing ─────────────────────────────────────────────────────────
    intent = classify(question)
    csv_docs = _active_csv_docs(thread_docs, retrieval_doc_ids)

    if _should_use_analytics(intent, csv_docs, has_attachment, thread_docs):
        intent = Intent.ANALYTICS

    # Collect pre-computed embedding (overlapped with DB I/O above; usually already done).
    # MUST be done before the URL-only check so we can selectively discard it.
    pre_embedding: tuple[str, list[float]] | None = None
    try:
        pre_embedding = await _enhance_task
    except Exception:
        pass

    # When the user's entire message is a bare URL:
    # 1. Replace the question with a summarization instruction so the LLM gets
    #    a proper directive instead of a raw URL string.
    # 2. Discard the pre-computed embedding (which was computed from the raw URL)
    #    so the pipeline re-embeds the summarization question for accurate URL
    #    chunk matching. Setting pre_embedding=None here is safe because we
    #    already awaited _enhance_task above.
    # 3. Skip Milvus retrieval entirely — the answer comes from the URL cache only.
    is_url_only = bool(_URL_ONLY_RE.match(question)) and has_url_cache
    effective_question = question
    if is_url_only:
        effective_question = f"Summarize the content of this page: {question.strip()}"
        pre_embedding = None  # force re-embed with the summarization question

    analytics_docs = csv_docs if (intent == Intent.ANALYTICS and csv_docs) else None
    token_stream, chunks = await _route_pipeline(
        question=effective_question,
        user_id=user_id,
        user_role=user_role,
        thread_id=thread_id,
        analytics_docs=analytics_docs,
        has_url_cache=has_url_cache,
        is_url_only=is_url_only,
        retrieval_doc_ids=retrieval_doc_ids,
        effective_memory=effective_memory,
        project_instructions=project_instructions,
        pending_doc_count=pending_doc_count,
        thread_docs_meta=thread_docs_meta,
        has_attachment=has_attachment,
        pre_embedding=pre_embedding,
    )

    citations = _build_citations(chunks, query=question)

    session.add(Message(
        thread_id=thread_id,
        user_id=user_id,
        role="user",
        content=question,
        attachments_json=attachments,
    ))
    await session.flush()

    async def _collect_and_persist() -> AsyncIterator[str]:
        parts: list[str] = []
        async for token in token_stream:
            if not token.startswith("\n[SUGGESTIONS]:"):
                parts.append(token)
            yield token
        await _persist_after_stream(
            session=session,
            thread_id=thread_id,
            user_id=user_id,
            question=question,
            full_answer="".join(parts),
            citations=citations,
            chunks=chunks,
            elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
        )

    return _collect_and_persist(), citations


async def answer_question(
    session: AsyncSession,
    user_id: int,
    user_role: str,
    thread_id: str,
    question: str,
    attachments: list[dict] | None = None,
) -> tuple[str, list[Citation]]:
    stream, citations = await answer_question_stream(
        session, user_id, user_role, thread_id, question, attachments
    )
    parts: list[str] = []
    async for token in stream:
        parts.append(token)
    return "".join(parts), citations
