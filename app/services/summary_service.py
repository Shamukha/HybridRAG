from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, Thread
from app.services.llm_service import call_llm

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_jinja = Environment(loader=FileSystemLoader(str(_PROMPTS_DIR)), autoescape=False)

# Re-summarize after this many new messages since last summary
_REFRESH_EVERY = 5


def _render_summary_prompt(messages: list[Message]) -> str:
    template = _jinja.get_template("summary_prompt.j2")
    return template.render(
        messages=[{"role": m.role, "content": m.content} for m in messages]
    )


async def maybe_refresh_summary(session: AsyncSession, thread: Thread) -> None:
    """Trigger re-summarization if enough new messages have arrived since last update."""
    count = thread.message_count or 0
    last_update_count = getattr(thread, "_last_summary_count", 0)

    if thread.summary is None or (count - last_update_count) >= _REFRESH_EVERY:
        await refresh_summary(session, thread)


async def refresh_summary(session: AsyncSession, thread: Thread) -> str:
    """Generate a fresh summary for the thread and persist it."""
    from sqlalchemy import select

    rows = list(
        (
            await session.scalars(
                select(Message)
                .where(Message.thread_id == thread.id)
                .order_by(Message.created_at.asc())
                .limit(60)
            )
        ).all()
    )

    if not rows:
        return ""

    prompt = _render_summary_prompt(rows)
    try:
        summary = await call_llm(prompt)
    except Exception as exc:
        logger.warning("Summary generation failed: %s", exc)
        summary = _fallback_summary(rows)

    thread.summary = summary
    thread.summary_updated_at = datetime.now(timezone.utc)
    await session.flush()
    return summary


def _fallback_summary(messages: list[Message]) -> str:
    """Plain-text fallback when the LLM is unavailable."""
    user_msgs = [m.content[:120] for m in messages if m.role == "user"][:5]
    topics = "; ".join(user_msgs)
    return f"This conversation covers: {topics}."
