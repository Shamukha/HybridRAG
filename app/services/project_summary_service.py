from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, Project, Thread
from app.services.llm_service import call_llm

logger = logging.getLogger(__name__)

_REFRESH_EVERY = 4  # re-summarize after this many new messages across project threads


async def maybe_refresh_project_summary(session: AsyncSession, project: Project) -> None:
    """Refresh the project summary after every _REFRESH_EVERY messages, or when none exists yet."""
    if project.summary is None:
        await refresh_project_summary(session, project)
        return

    # Count total messages across all threads in this project
    from sqlalchemy import func
    from app.db.models import Thread as ThreadModel
    result = await session.execute(
        select(func.count(Message.id))
        .join(ThreadModel, ThreadModel.id == Message.thread_id)
        .where(ThreadModel.project_id == project.id)
    )
    total_messages = result.scalar_one_or_none() or 0

    if total_messages % _REFRESH_EVERY == 0:
        await refresh_project_summary(session, project)


async def refresh_project_summary(session: AsyncSession, project: Project) -> str:
    """Generate a fresh rolling summary of all threads in the project."""
    thread_rows = list(
        (await session.scalars(
            select(Thread)
            .where(Thread.project_id == project.id)
            .order_by(Thread.updated_at.desc())
            .limit(10)
        )).all()
    )

    if not thread_rows:
        return ""

    # Gather up to 5 recent messages per thread
    snippets: list[str] = []
    for thread in thread_rows:
        msgs = list(
            (await session.scalars(
                select(Message)
                .where(Message.thread_id == thread.id)
                .order_by(Message.created_at.desc())
                .limit(5)
            )).all()
        )
        if msgs:
            thread_text = f"[Thread: {thread.title}]\n" + "\n".join(
                f"{m.role.capitalize()}: {m.content[:200]}" for m in reversed(msgs)
            )
            snippets.append(thread_text)

    if not snippets:
        return ""

    combined = "\n\n---\n\n".join(snippets)
    prompt = (
        "You are summarizing a project workspace. "
        "Below are recent conversations from threads in this project.\n\n"
        f"{combined}\n\n"
        "Write a concise 2-4 sentence summary of what this project is about, "
        "the main topics discussed, and any key outcomes or decisions. "
        "Do not use bullet points — write flowing prose."
    )

    try:
        summary = await call_llm(prompt)
    except Exception as exc:
        logger.warning("Project summary generation failed: %s", exc)
        titles = ", ".join(t.title for t in thread_rows[:5])
        summary = f"Project containing threads: {titles}."

    project.summary = summary
    project.summary_updated_at = datetime.now(timezone.utc)
    await session.flush()
    return summary
