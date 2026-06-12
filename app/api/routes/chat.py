from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Annotated, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_role
from app.db.models import Message, MessageFeedback, Project, Thread, User
from app.db.session import get_db
from app.repositories import thread_repo
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    CreateThreadRequest,
    FeedbackOut,
    FeedbackRequest,
    MessageOut,
    ProjectCreate,
    ProjectOut,
    ProjectSummaryOut,
    ProjectUpdate,
    ThreadOut,
    ThreadSummaryOut,
)
from app.services.rag_service import answer_question, answer_question_stream
from app.services.project_summary_service import refresh_project_summary
from app.services.summary_service import refresh_summary

router = APIRouter(prefix="/chat", tags=["chat"])

_DB = Annotated[AsyncSession, Depends(get_db)]
_VIEWER = Annotated[User, Depends(require_role("viewer"))]

_THREAD_NOT_FOUND = "Thread not found"
_404 = {404: {"description": _THREAD_NOT_FOUND}}


# ── Project CRUD ───────────────────────────────────────────────────────────────

_PROJECT_NOT_FOUND = "Project not found"
_404_PROJECT = {404: {"description": _PROJECT_NOT_FOUND}}

#create a new project for the authenticated user. The route accepts a payload containing the project's name and description, generates a unique ID for the project, and saves it to the database with timestamps for creation and last update. The newly created project is then returned in the response.
@router.post("/projects", response_model=ProjectOut)
async def create_project_route(payload: ProjectCreate, db: _DB, user: _VIEWER):
    now = datetime.now(timezone.utc)
    project = Project(
        id=str(uuid.uuid4()),
        user_id=user.id,
        name=payload.name,
        description=payload.description,
        instructions=payload.instructions,
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    await db.flush()
    await db.refresh(project)
    await db.commit()
    return project

#list projects belonging to the authenticated user, ordered by the most recently updated. The route queries the database for projects associated with the user's ID and returns them in descending order of their updated_at timestamp, allowing users to see their most recent projects first.
@router.get("/projects", response_model=list[ProjectOut])
async def list_projects_route(db: _DB, user: _VIEWER):
    from sqlalchemy import select as sa_select
    rows = list(
        (await db.scalars(
            sa_select(Project)
            .where(Project.user_id == user.id)
            .order_by(Project.updated_at.desc())
        )).all()
    )
    return rows

#read project by id, ensuring that the project belongs to the authenticated user. If the project is not found or does not belong to the user, a 404 error is raised. Otherwise, the project details are returned.
@router.get("/projects/{project_id}", response_model=ProjectOut, responses=_404_PROJECT)
async def get_project_route(project_id: str, db: _DB, user: _VIEWER):
    project = await db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail=_PROJECT_NOT_FOUND)
    return project

#update project including instructions, which is a new field that can be used to provide additional context or guidelines for the project. The update route allows users to modify the project's name, description, and instructions, and it also updates the project's updated_at timestamp to reflect the changes.
@router.patch("/projects/{project_id}", response_model=ProjectOut, responses=_404_PROJECT)
async def update_project_route(project_id: str, payload: ProjectUpdate, db: _DB, user: _VIEWER):
    project = await db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail=_PROJECT_NOT_FOUND)
    if payload.name is not None:
        project.name = payload.name
    if payload.description is not None:
        project.description = payload.description
    if payload.instructions is not None:
        project.instructions = payload.instructions
    project.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/projects/{project_id}", responses=_404_PROJECT)
async def delete_project_route(project_id: str, db: _DB, user: _VIEWER):
    project = await db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail=_PROJECT_NOT_FOUND)
    await db.delete(project)
    await db.commit()
    return {"ok": True}


@router.get("/projects/{project_id}/summary", response_model=ProjectSummaryOut, responses=_404_PROJECT)
async def get_project_summary_route(project_id: str, db: _DB, user: _VIEWER):
    project = await db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail=_PROJECT_NOT_FOUND)
    return ProjectSummaryOut(
        project_id=project_id,
        summary=project.summary,
        summary_updated_at=project.summary_updated_at,
    )


@router.post("/projects/{project_id}/summary/regenerate", response_model=ProjectSummaryOut, responses=_404_PROJECT)
async def regenerate_project_summary_route(project_id: str, db: _DB, user: _VIEWER):
    project = await db.get(Project, project_id)
    if not project or project.user_id != user.id:
        raise HTTPException(status_code=404, detail=_PROJECT_NOT_FOUND)
    summary = await refresh_project_summary(db, project)
    await db.commit()
    return ProjectSummaryOut(
        project_id=project_id,
        summary=summary,
        summary_updated_at=project.summary_updated_at,
    )


# ── Thread CRUD ────────────────────────────────────────────────────────────────

@router.post("/threads", response_model=ThreadOut, responses={403: {"description": "Invalid project_id"}})
async def create_thread_route(payload: CreateThreadRequest, db: _DB, user: _VIEWER):
    # Validate project ownership when project_id is provided
    if payload.project_id:
        project = await db.get(Project, payload.project_id)
        if not project or project.user_id != user.id:
            raise HTTPException(status_code=403, detail="Invalid project_id")

    thread = Thread(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title=payload.title,
        project_id=payload.project_id,
    )
    thread = await thread_repo.create(db, thread)
    await db.commit()
    return thread


@router.get("/threads", response_model=list[ThreadOut])
async def list_threads_route(db: _DB, user: _VIEWER):
    return await thread_repo.list_by_user(db, user.id)


@router.delete("/threads/{thread_id}", responses=_404)
async def delete_thread_route(thread_id: str, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)
    await thread_repo.delete(db, thread)
    await db.commit()
    return {"ok": True}


# ── Messages ───────────────────────────────────────────────────────────────────

@router.get("/threads/{thread_id}/messages", response_model=list[MessageOut], responses=_404)
async def list_messages_route(thread_id: str, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)
    rows = (
        await db.scalars(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.asc())
        )
    ).all()
    return list(rows)


@router.post("/threads/{thread_id}/message", response_model=ChatResponse, responses=_404)
async def send_message_route(thread_id: str, payload: ChatRequest, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)

    answer, citations = await answer_question(
        session=db,
        user_id=user.id,
        user_role=user.role.value,
        thread_id=thread_id,
        question=payload.message,
        attachments=payload.attachments,
    )
    return ChatResponse(answer=answer, citations=citations, thread_id=thread_id)


@router.post("/threads/{thread_id}/message/stream", responses=_404)
async def stream_message_route(thread_id: str, payload: ChatRequest, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)

    token_stream, citations = await answer_question_stream(
        session=db,
        user_id=user.id,
        user_role=user.role.value,
        thread_id=thread_id,
        question=payload.message,
        attachments=payload.attachments,
    )

    async def _sse() -> AsyncIterator[str]:
        # First emit citations as a typed event so the frontend can render sources immediately
        if citations:
            citation_data = [c.model_dump() for c in citations]
            yield f"data: [CITATIONS]:{json.dumps(citation_data)}\n\n"

        async for token in token_stream:
            # Intercept the suggestions event injected by the orchestration layer
            if token.startswith("\n[SUGGESTIONS]:"):
                payload_str = token[len("\n[SUGGESTIONS]:"):]
                yield f"data: [SUGGESTIONS]:{payload_str}\n\n"
            else:
                # JSON-encode the token so that \n inside markdown
                # (headers, bullets, paragraphs) survives SSE line splitting.
                yield f"data: {json.dumps(token)}\n\n"

        yield "data: [DONE]\n\n"

    return StreamingResponse(_sse(), media_type="text/event-stream")


# ── Message feedback ───────────────────────────────────────────────────────────

@router.post("/messages/{message_id}/feedback", response_model=FeedbackOut, responses=_404)
async def message_feedback_route(
    message_id: int,
    payload: FeedbackRequest,
    db: _DB,
    user: _VIEWER,
):
    msg = await db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    existing = (
        await db.scalars(
            select(MessageFeedback)
            .where(
                MessageFeedback.message_id == message_id,
                MessageFeedback.user_id == user.id,
            )
        )
    ).first()

    if existing:
        existing.rating = payload.rating
        existing.comment = payload.comment
        fb = existing
    else:
        fb = MessageFeedback(
            message_id=message_id,
            user_id=user.id,
            rating=payload.rating,
            comment=payload.comment,
        )
        db.add(fb)

    await db.commit()
    await db.refresh(fb)
    return fb


# ── Thread summary ─────────────────────────────────────────────────────────────

@router.get("/threads/{thread_id}/summary", response_model=ThreadSummaryOut, responses=_404)
async def get_thread_summary_route(thread_id: str, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)
    return ThreadSummaryOut(
        thread_id=thread_id,
        summary=thread.summary,
        summary_updated_at=thread.summary_updated_at,
    )


@router.post(
    "/threads/{thread_id}/summary/regenerate",
    response_model=ThreadSummaryOut,
    responses=_404,
)
async def regenerate_summary_route(thread_id: str, db: _DB, user: _VIEWER):
    thread = await thread_repo.get_by_id(db, thread_id)
    if not thread or thread.user_id != user.id:
        raise HTTPException(status_code=404, detail=_THREAD_NOT_FOUND)

    summary = await refresh_summary(db, thread)
    await db.commit()
    return ThreadSummaryOut(
        thread_id=thread_id,
        summary=summary,
        summary_updated_at=thread.summary_updated_at,
    )
