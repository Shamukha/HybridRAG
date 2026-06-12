from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Document, Thread, ThreadDocument
from app.repositories import document_repo
from app.services.storage_service import MinioStorage


async def enqueue_file(
    session: AsyncSession,
    owner_id: int,
    filename: str,
    content_type: str,
    content: bytes,
    allowed_roles: list[str] | None,
    thread_id: str | None = None,
) -> Document:
    """Upload to MinIO, create Document record (status=pending). Caller handles processing."""
    settings = get_settings()
    allowed = allowed_roles or settings.default_allowed_roles

    storage = MinioStorage()
    key = storage.put_bytes(content, filename, content_type)

    doc = Document(
        owner_id=owner_id,
        filename=filename,
        content_type=content_type,
        storage_key=key,
        metadata_json={"queued_at": datetime.now(timezone.utc).isoformat()},
        allowed_roles=allowed,
        status="pending",
    )
    doc = await document_repo.create(session, doc)

    if thread_id:
        thread = await session.get(Thread, thread_id)
        if thread and thread.user_id == owner_id:
            session.add(ThreadDocument(thread_id=thread_id, document_id=doc.id, user_id=owner_id))
            await session.flush()

    await session.commit()
    await session.refresh(doc)
    return doc


async def process_document_now(
    document_id: int,
    storage_key: str,
    filename: str,
    content_type: str,
    owner_id: int,
    allowed_roles: list[str],
    team_id: str | None = None,
) -> None:
    """Run ingestion synchronously (no Celery). Used as a FastAPI background task."""
    from app.workers.tasks import _ingest_async

    try:
        await _ingest_async(
            document_id=document_id,
            storage_key=storage_key,
            filename=filename,
            content_type=content_type,
            owner_id=owner_id,
            allowed_roles=allowed_roles,
            team_id=team_id,
        )
    except Exception:
        pass  # _ingest_async already sets status=failed on the doc
