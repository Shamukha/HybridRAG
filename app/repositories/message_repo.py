from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, Thread


async def list_by_thread(session: AsyncSession, thread_id: str, limit: int = 10) -> list[Message]:
    rows = (
        await session.scalars(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
    ).all()
    return list(reversed(rows))


async def search_long_term(session: AsyncSession, user_id: int, terms: list[str], limit: int = 4) -> list[Message]:
    if not terms:
        return []
    filters = [Message.content.ilike(f"%{t}%") for t in terms]
    return list(
        (
            await session.scalars(
                select(Message)
                .join(Thread, Message.thread_id == Thread.id)
                .where(Thread.user_id == user_id, or_(*filters))
                .order_by(Message.created_at.desc())
                .limit(limit)
            )
        ).all()
    )


async def add(session: AsyncSession, message: Message) -> Message:
    session.add(message)
    await session.flush()
    return message
