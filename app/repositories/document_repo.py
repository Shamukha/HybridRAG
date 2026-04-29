from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, DocumentChunk, ThreadDocument


async def get_by_id(session: AsyncSession, doc_id: int) -> Document | None:
    return await session.get(Document, doc_id)


async def create(session: AsyncSession, doc: Document) -> Document:
    session.add(doc)
    await session.flush()
    await session.refresh(doc)
    return doc


async def list_all(session: AsyncSession) -> list[Document]:
    return list((await session.scalars(select(Document).order_by(Document.created_at.desc()))).all())


async def list_by_thread(session: AsyncSession, thread_id: str) -> list[int]:
    rows = (
        await session.scalars(
            select(ThreadDocument.document_id).where(ThreadDocument.thread_id == thread_id)
        )
    ).all()
    return list(rows)


async def update_status(session: AsyncSession, doc_id: int, status: str) -> None:
    doc = await session.get(Document, doc_id)
    if doc:
        doc.status = status
        await session.flush()


async def update_permissions(session: AsyncSession, doc_id: int, allowed_roles: list[str]) -> Document | None:
    doc = await session.get(Document, doc_id)
    if doc:
        doc.allowed_roles = allowed_roles
        await session.flush()
        await session.refresh(doc)
    return doc


async def add_chunk(session: AsyncSession, chunk: DocumentChunk) -> DocumentChunk:
    session.add(chunk)
    await session.flush()
    return chunk
