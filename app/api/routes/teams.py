from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.db.models import (
    Document,
    Team,
    TeamDocument,
    TeamMember,
    TeamRestriction,
    Thread,
    ThreadDocument,
    User,
)
from app.schemas.chat import ThreadOut
from app.db.session import get_db
from app.schemas.team import (
    AddMemberRequest,
    MyAccessOut,
    RestrictionRequest,
    TeamCreate,
    TeamDetailOut,
    TeamDocumentOut,
    TeamMemberOut,
    TeamOut,
)
from app.services.ingestion_service import enqueue_file, process_document_now
from app.services.team_service import accessible_team_doc_ids, restricted_doc_ids_for

router = APIRouter(prefix="/teams", tags=["teams"])

_DB = Annotated[AsyncSession, Depends(get_db)]
_USER = Annotated[User, Depends(get_current_user)]
_MANAGER = Annotated[User, Depends(require_role("manager"))]

_TEAM_NOT_FOUND = "Team not found"
_NOT_MANAGER_OF_TEAM = "Only the team's manager can perform this action"


async def _get_team_or_404(db: AsyncSession, team_id: str) -> Team:
    team = await db.get(Team, team_id)
    if not team:
        raise HTTPException(status_code=404, detail=_TEAM_NOT_FOUND)
    return team


async def _ensure_manager_of(db: AsyncSession, team_id: str, user: User) -> Team:
    team = await _get_team_or_404(db, team_id)
    if user.role.value != "admin" and team.manager_id != user.id:
        raise HTTPException(status_code=403, detail=_NOT_MANAGER_OF_TEAM)
    return team


async def _ensure_member_or_manager(db: AsyncSession, team_id: str, user: User) -> Team:
    team = await _get_team_or_404(db, team_id)
    if user.role.value == "admin" or team.manager_id == user.id:
        return team
    is_member = await db.scalar(
        select(func.count())
        .select_from(TeamMember)
        .where(TeamMember.team_id == team_id, TeamMember.user_id == user.id)
    )
    if not is_member:
        raise HTTPException(status_code=403, detail="Not a member of this team")
    return team


# ── Manager: create team ──────────────────────────────────────────────────────

@router.post("", response_model=TeamOut, status_code=201)
async def create_team(payload: TeamCreate, db: _DB, user: _MANAGER):
    team = Team(
        id=str(uuid4()),
        name=payload.name,
        description=payload.description,
        manager_id=user.id,
    )
    db.add(team)
    await db.commit()
    await db.refresh(team)
    return TeamOut(
        id=team.id,
        name=team.name,
        description=team.description,
        manager_id=team.manager_id,
        created_at=team.created_at,
        member_count=0,
        document_count=0,
    )


# ── Manager: delete team ─────────────────────────────────────────────────────

@router.delete("/{team_id}", status_code=204)
async def delete_team(team_id: str, db: _DB, user: _MANAGER):
    team = await _ensure_manager_of(db, team_id, user)
    await db.delete(team)
    await db.commit()


# ── Both: list teams I belong to or manage ───────────────────────────────────

@router.get("", response_model=list[TeamOut])
async def list_my_teams(db: _DB, user: _USER):
    if user.role.value == "admin":
        teams = list((await db.scalars(select(Team).order_by(Team.created_at.desc()))).all())
    else:
        managed_ids = set((await db.scalars(select(Team.id).where(Team.manager_id == user.id))).all())
        member_ids = set((await db.scalars(select(TeamMember.team_id).where(TeamMember.user_id == user.id))).all())
        all_ids = managed_ids | member_ids
        if all_ids:
            teams = list((await db.scalars(
                select(Team).where(Team.id.in_(all_ids)).order_by(Team.created_at.desc())
            )).all())
        else:
            teams = []

    out: list[TeamOut] = []
    for t in teams:
        member_count = await db.scalar(
            select(func.count()).select_from(TeamMember).where(TeamMember.team_id == t.id)
        )
        doc_count = await db.scalar(
            select(func.count()).select_from(TeamDocument).where(TeamDocument.team_id == t.id)
        )
        out.append(TeamOut(
            id=t.id, name=t.name, description=t.description,
            manager_id=t.manager_id, created_at=t.created_at,
            member_count=member_count or 0, document_count=doc_count or 0,
        ))
    return out


# ── Both: team detail (members + docs, with restriction flag for this user) ──

@router.get("/{team_id}", response_model=TeamDetailOut)
async def get_team(team_id: str, db: _DB, user: _USER):
    team = await _ensure_member_or_manager(db, team_id, user)

    member_rows = (
        await db.execute(
            select(TeamMember, User)
            .join(User, User.id == TeamMember.user_id)
            .where(TeamMember.team_id == team_id)
            .order_by(TeamMember.joined_at.asc())
        )
    ).all()
    members = [
        TeamMemberOut(
            user_id=u.id, email=u.email, full_name=u.full_name, added_at=tm.joined_at
        )
        for tm, u in member_rows
    ]

    doc_rows = (
        await db.execute(
            select(TeamDocument, Document)
            .join(Document, Document.id == TeamDocument.document_id)
            .where(TeamDocument.team_id == team_id)
            .order_by(TeamDocument.created_at.desc())
        )
    ).all()

    # Restrictions specific to the requesting user
    restrict_q = await db.execute(
        select(TeamRestriction.document_id)
        .where(TeamRestriction.team_id == team_id, TeamRestriction.user_id == user.id)
    )
    user_restricted_docs = {row[0] for row in restrict_q.all()}

    documents = [
        TeamDocumentOut(
            document_id=d.id,
            filename=d.filename,
            status=d.status,
            added_at=td.created_at,
            restricted=d.id in user_restricted_docs,
        )
        for td, d in doc_rows
    ]

    member_count = len(members)
    doc_count = len(documents)
    return TeamDetailOut(
        id=team.id, name=team.name, description=team.description,
        manager_id=team.manager_id, created_at=team.created_at,
        member_count=member_count, document_count=doc_count,
        members=members, documents=documents,
    )


# ── Manager: add / remove members ────────────────────────────────────────────

@router.post("/{team_id}/members", response_model=TeamMemberOut, status_code=201)
async def add_member(team_id: str, payload: AddMemberRequest, db: _DB, user: _MANAGER):
    await _ensure_manager_of(db, team_id, user)

    target = await db.scalar(select(User).where(User.email == payload.email))
    if not target:
        raise HTTPException(status_code=404, detail=f"No user with email {payload.email}")

    existing = await db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == target.id
        )
    )
    if existing:
        return TeamMemberOut(
            user_id=target.id, email=target.email, full_name=target.full_name,
            added_at=existing.joined_at,
        )

    tm = TeamMember(team_id=team_id, user_id=target.id)
    db.add(tm)
    await db.commit()
    await db.refresh(tm)
    return TeamMemberOut(
        user_id=target.id, email=target.email, full_name=target.full_name,
        added_at=tm.joined_at,
    )


@router.delete("/{team_id}/members/{user_id}", status_code=204)
async def remove_member(team_id: str, user_id: int, db: _DB, user: _MANAGER):
    await _ensure_manager_of(db, team_id, user)
    await db.execute(
        delete(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == user_id
        )
    )
    # Also drop any restrictions for this user in this team
    await db.execute(
        delete(TeamRestriction).where(
            TeamRestriction.team_id == team_id, TeamRestriction.user_id == user_id
        )
    )
    await db.commit()


# ── Manager: upload / link / remove team documents ───────────────────────────

@router.post("/{team_id}/documents/upload", response_model=TeamDocumentOut, status_code=202)
async def upload_team_document(
    team_id: str,
    db: _DB,
    user: _MANAGER,
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File(...)],
    allowed_roles: Annotated[str | None, Form()] = None,
):
    await _ensure_manager_of(db, team_id, user)

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")

    roles = [r.strip() for r in allowed_roles.split(",")] if allowed_roles else None

    doc = await enqueue_file(
        session=db,
        owner_id=user.id,
        filename=file.filename or "upload",
        content_type=file.content_type or "application/octet-stream",
        content=content,
        allowed_roles=roles,
    )

    td = TeamDocument(team_id=team_id, document_id=doc.id, uploaded_by=user.id)
    db.add(td)
    await db.commit()
    await db.refresh(td)

    background_tasks.add_task(
        process_document_now,
        document_id=doc.id,
        storage_key=doc.storage_key,
        filename=doc.filename,
        content_type=doc.content_type,
        owner_id=user.id,
        allowed_roles=doc.allowed_roles,
        team_id=team_id,
    )

    return TeamDocumentOut(
        document_id=doc.id, filename=doc.filename, status=doc.status,
        added_at=td.created_at, restricted=False,
    )


@router.delete("/{team_id}/documents/{doc_id}", status_code=204)
async def remove_team_document(team_id: str, doc_id: int, db: _DB, user: _MANAGER):
    await _ensure_manager_of(db, team_id, user)
    await db.execute(
        delete(TeamDocument).where(
            TeamDocument.team_id == team_id, TeamDocument.document_id == doc_id
        )
    )
    await db.execute(
        delete(TeamRestriction).where(
            TeamRestriction.team_id == team_id, TeamRestriction.document_id == doc_id
        )
    )
    await db.commit()


# ── Manager: per-(user, doc) restrictions ────────────────────────────────────

@router.post("/{team_id}/restrictions", status_code=201)
async def add_restriction(team_id: str, payload: RestrictionRequest, db: _DB, user: _MANAGER):
    await _ensure_manager_of(db, team_id, user)

    # Sanity: user must be a member, doc must be in this team
    is_member = await db.scalar(
        select(func.count()).select_from(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == payload.user_id
        )
    )
    if not is_member:
        raise HTTPException(status_code=400, detail="Target user is not a team member")

    has_doc = await db.scalar(
        select(func.count()).select_from(TeamDocument).where(
            TeamDocument.team_id == team_id, TeamDocument.document_id == payload.document_id
        )
    )
    if not has_doc:
        raise HTTPException(status_code=400, detail="Document is not in this team")

    existing = await db.scalar(
        select(TeamRestriction).where(
            TeamRestriction.team_id == team_id,
            TeamRestriction.user_id == payload.user_id,
            TeamRestriction.document_id == payload.document_id,
        )
    )
    if existing:
        return {"status": "exists"}

    db.add(TeamRestriction(
        team_id=team_id, user_id=payload.user_id, document_id=payload.document_id
    ))
    await db.commit()
    return {"status": "created"}


@router.delete("/{team_id}/restrictions", status_code=204)
async def remove_restriction(
    team_id: str, payload: RestrictionRequest, db: _DB, user: _MANAGER,
):
    await _ensure_manager_of(db, team_id, user)
    await db.execute(
        delete(TeamRestriction).where(
            TeamRestriction.team_id == team_id,
            TeamRestriction.user_id == payload.user_id,
            TeamRestriction.document_id == payload.document_id,
        )
    )
    await db.commit()


# ── User: my access (own docs + team docs with restrictions flagged) ─────────

@router.get("/me/access", response_model=MyAccessOut)
async def my_access(db: _DB, user: _USER):
    own_rows = list(
        (
            await db.scalars(
                select(Document).where(Document.owner_id == user.id).order_by(Document.created_at.desc())
            )
        ).all()
    )
    own = [
        TeamDocumentOut(
            document_id=d.id, filename=d.filename, status=d.status,
            added_at=d.created_at, restricted=False,
        )
        for d in own_rows
    ]

    # Team docs visible via membership, with restriction flag
    member_team_ids = list(
        (
            await db.scalars(
                select(TeamMember.team_id).where(TeamMember.user_id == user.id)
            )
        ).all()
    )
    if not member_team_ids:
        return MyAccessOut(own_documents=own, team_documents=[])

    rows = (
        await db.execute(
            select(TeamDocument, Document)
            .join(Document, Document.id == TeamDocument.document_id)
            .where(TeamDocument.team_id.in_(member_team_ids))
            .order_by(TeamDocument.created_at.desc())
        )
    ).all()

    restricted = await restricted_doc_ids_for(db, user.id)
    team_docs = [
        TeamDocumentOut(
            document_id=d.id, filename=d.filename, status=d.status,
            added_at=td.created_at, restricted=d.id in restricted,
        )
        for td, d in rows
    ]
    return MyAccessOut(own_documents=own, team_documents=team_docs)


# ── User helper for chat: doc IDs to scope retrieval to in this team ─────────

@router.post("/{team_id}/threads", response_model=ThreadOut, status_code=201)
async def create_team_thread(team_id: str, db: _DB, user: _USER):
    """Create a new chat thread scoped to this team.

    Auto-attaches every team document the requesting user can retrieve from
    (i.e. team docs minus their per-(user, doc) restrictions). The existing
    chat retrieval flow then sees these as `thread_doc_ids` and constrains
    Milvus search accordingly — providing per-thread isolation.
    """
    await _ensure_member_or_manager(db, team_id, user)

    now = datetime.now(timezone.utc)
    thread = Thread(
        id=str(uuid4()),
        user_id=user.id,
        title="Team Chat",
        project_id=None,
        team_id=team_id,
        created_at=now,
        updated_at=now,
    )
    db.add(thread)
    await db.flush()

    # Resolve accessible team doc IDs and link them to the new thread
    accessible = await accessible_team_doc_ids(db, user.id)
    team_doc_ids = list(
        (
            await db.scalars(
                select(TeamDocument.document_id).where(TeamDocument.team_id == team_id)
            )
        ).all()
    )
    linkable = [d for d in team_doc_ids if d in set(accessible)]
    for doc_id in linkable:
        db.add(ThreadDocument(thread_id=thread.id, document_id=doc_id, user_id=user.id))

    await db.commit()
    await db.refresh(thread)
    return thread


@router.get("/{team_id}/retrievable-doc-ids", response_model=list[int])
async def team_retrievable_doc_ids(team_id: str, db: _DB, user: _USER):
    """Return doc IDs in this team that the requesting user can retrieve from
    (i.e. team docs minus restrictions). The frontend passes this list when
    starting a chat scoped to a team."""
    await _ensure_member_or_manager(db, team_id, user)
    all_ids = await accessible_team_doc_ids(db, user.id)
    # Filter to this specific team
    team_doc_rows = (
        await db.scalars(
            select(TeamDocument.document_id).where(TeamDocument.team_id == team_id)
        )
    ).all()
    team_doc_set = set(team_doc_rows)
    return [d for d in all_ids if d in team_doc_set]


# ── Manager: list all restrictions for a team ─────────────────────────────────

class RestrictionEntry(BaseModel):
    user_id: int
    document_id: int

    class Config:
        from_attributes = True


@router.get("/{team_id}/restrictions", response_model=list[RestrictionEntry])
async def list_team_restrictions(team_id: str, db: _DB, user: _MANAGER):
    """Return all per-(user, doc) restrictions for this team (manager view)."""
    await _ensure_manager_of(db, team_id, user)
    rows = list(
        (
            await db.scalars(
                select(TeamRestriction)
                .where(TeamRestriction.team_id == team_id)
            )
        ).all()
    )
    return [RestrictionEntry(user_id=r.user_id, document_id=r.document_id) for r in rows]


# ── Manager/member: list threads for a team ───────────────────────────────────

@router.get("/{team_id}/threads", response_model=list[ThreadOut])
async def list_team_threads(team_id: str, db: _DB, user: _USER):
    """Return threads that belong to this team, scoped to the requesting user."""
    await _ensure_member_or_manager(db, team_id, user)
    threads = list(
        (
            await db.scalars(
                select(Thread)
                .where(Thread.team_id == team_id, Thread.user_id == user.id)
                .order_by(Thread.updated_at.desc())
            )
        ).all()
    )
    return threads
