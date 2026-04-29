from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_role
from app.db.models import Document, Thread, ThreadDocument, User
from app.db.session import get_db
from app.repositories import document_repo
from app.schemas.ingest import DocumentOut, UpdatePermissionsRequest
from app.services.ingestion_service import enqueue_file, process_document_now

router = APIRouter(prefix="/ingest", tags=["ingest"])

_DB = Annotated[AsyncSession, Depends(get_db)]
_VIEWER = Annotated[User, Depends(require_role("analyst"))]
_MANAGER = Annotated[User, Depends(require_role("manager"))]

_DOC_NOT_FOUND = "Document not found"

_400 = {400: {"description": "Bad request"}}
_403 = {403: {"description": "Forbidden"}}
_404 = {404: {"description": _DOC_NOT_FOUND}}


@router.post(
    "/upload",
    response_model=DocumentOut,
    status_code=202,
    responses={400: {"description": "Empty file"}, 403: {"description": "Invalid thread_id"}},
)
async def upload_route(
    db: _DB,
    user: _VIEWER,
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
    allowed_roles: Annotated[str | None, Form()] = None,
    thread_id: Annotated[str | None, Form()] = None,
):
    roles = [r.strip() for r in allowed_roles.split(",")] if allowed_roles else None
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")

    if thread_id:
        thread = await db.get(Thread, thread_id)
        if not thread or thread.user_id != user.id:
            raise HTTPException(status_code=403, detail="Invalid thread_id")

    doc = await enqueue_file(
        session=db,
        owner_id=user.id,
        filename=file.filename or "upload",
        content_type=file.content_type or "application/octet-stream",
        content=content,
        allowed_roles=roles,
        thread_id=thread_id,
    )

    # Process immediately in background (no Celery needed)
    background_tasks.add_task(
        process_document_now,
        document_id=doc.id,
        storage_key=doc.storage_key,
        filename=doc.filename,
        content_type=doc.content_type,
        owner_id=user.id,
        allowed_roles=doc.allowed_roles,
    )

    return doc


@router.get("/documents/{doc_id}/status", response_model=DocumentOut, responses=_404)
async def document_status_route(doc_id: int, db: _DB, user: _VIEWER):
    doc = await document_repo.get_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=_DOC_NOT_FOUND)
    return doc


@router.get("/documents", response_model=list[DocumentOut])
async def list_docs_route(db: _DB, user: _VIEWER):
    docs = await document_repo.list_all(db)
    if user.role.value == "admin":
        return docs
    return [d for d in docs if user.role.value in (d.allowed_roles or []) or d.owner_id == user.id]


@router.put("/documents/{doc_id}/permissions", response_model=DocumentOut, responses=_404)
async def update_permissions_route(
    doc_id: int,
    payload: UpdatePermissionsRequest,
    db: _DB,
    user: _MANAGER,
):
    doc = await document_repo.update_permissions(db, doc_id, payload.allowed_roles)
    if not doc:
        raise HTTPException(status_code=404, detail=_DOC_NOT_FOUND)
    await db.commit()
    return doc


@router.delete("/documents/{doc_id}", status_code=204, responses=_404)
async def delete_document_route(doc_id: int, db: _DB, user: _MANAGER):
    doc = await document_repo.get_by_id(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=_DOC_NOT_FOUND)

    from app.rag.vector_store import MilvusVectorStore
    MilvusVectorStore().delete_by_document(doc_id)

    await db.delete(doc)
    await db.commit()


@router.get("/threads/{thread_id}/documents", response_model=list[DocumentOut])
async def list_thread_documents_route(thread_id: str, db: _DB, user: _VIEWER):
    rows = (
        await db.scalars(
            select(Document)
            .join(ThreadDocument, ThreadDocument.document_id == Document.id)
            .where(ThreadDocument.thread_id == thread_id, ThreadDocument.user_id == user.id)
            .order_by(Document.created_at.asc())
        )
    ).all()
    return list(rows)
