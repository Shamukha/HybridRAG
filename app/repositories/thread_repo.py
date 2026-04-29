from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Thread, ThreadDocument


async def get_by_id(session: AsyncSession, thread_id: str) -> Thread | None:
    return await session.get(Thread, thread_id)


async def create(session: AsyncSession, thread: Thread) -> Thread:
    session.add(thread)
    await session.flush()
    await session.refresh(thread)
    return thread


async def list_by_user(session: AsyncSession, user_id: int) -> list[Thread]:
    return list(
        (
            await session.scalars(
                select(Thread)
                .where(Thread.user_id == user_id)
                .order_by(Thread.updated_at.desc())
            )
        ).all()
    )


async def delete(session: AsyncSession, thread: Thread) -> None:
    await session.delete(thread)
    await session.flush()


async def link_document(session: AsyncSession, link: ThreadDocument) -> None:
    session.add(link)
    await session.flush()
