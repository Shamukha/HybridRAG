from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, Thread, ThreadDocument
from app.repositories import message_repo, thread_repo
from app.schemas.chat import Citation
from app.services.metrics_service import log_query
from app.services.orchestration_service import run_rag_pipeline
from app.services.summary_service import maybe_refresh_summary


_MIN_CITE_SCORE = 0.3


def _build_citations(chunks: list[dict]) -> list[Citation]:
    """Convert retrieval chunks to citation objects, filtering low-confidence and URL sources."""
    seen_docs: set[int] = set()
    result: list[Citation] = []
    for c in chunks:
        score = float(c.get("rerank_score", c.get("fused_score", 0.0)))
        doc_id = c.get("document_id", 0)
        filename = c.get("filename", "")
        if not filename or filename.startswith("http") or score < _MIN_CITE_SCORE:
            continue
        if doc_id in seen_docs:
            continue
        seen_docs.add(doc_id)
        result.append(Citation(
            document_id=doc_id,
            filename=filename,
            chunk_id=c.get("chunk_id", ""),
            snippet=c.get("content", "")[:220],
            score=score,
        ))
    return result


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
        try:
            await maybe_refresh_summary(session, thread)
            await session.commit()
        except Exception:
            pass


async def answer_question_stream(
    session: AsyncSession,
    user_id: int,
    user_role: str,
    thread_id: str,
    question: str,
    attachments: list[dict] | None = None,
) -> tuple[AsyncIterator[str], list[Citation]]:
    start = time.perf_counter()

    # Build memory context — only from current thread to avoid cross-thread contamination
    recent = await message_repo.list_by_thread(session, thread_id, limit=8)
    memory = [{"role": m.role, "content": m.content} for m in recent]

    # Resolve thread-scoped document IDs
    thread_doc_rows = await session.execute(
        select(ThreadDocument.document_id).where(ThreadDocument.thread_id == thread_id)
    )
    thread_doc_ids = [r[0] for r in thread_doc_rows]

    token_stream, chunks, _ = await run_rag_pipeline(
        query=question,
        user_id=user_id,
        user_role=user_role,
        thread_doc_ids=thread_doc_ids or None,
        memory_messages=memory,
    )

    citations = _build_citations(chunks)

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
