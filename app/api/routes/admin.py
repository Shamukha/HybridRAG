from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.db.models import Document, Message, QueryLog, Role, Thread, User
from app.db.session import get_db
from app.schemas.admin import AssignRoleRequest, RoleUpdateRequest, UserAdminOut

router = APIRouter(prefix="/admin", tags=["admin"])

_DB = Annotated[AsyncSession, Depends(get_db)]
_MANAGER = Annotated[User, Depends(require_role("manager"))]
_ADMIN = Annotated[User, Depends(require_role("admin"))]
_CURRENT = Annotated[User, Depends(get_current_user)]

_VALID_ROLES = {r.value for r in Role}

_ERR_INVALID_ROLE = "Invalid role"
_ERR_USER_NOT_FOUND = "User not found"

_400 = {400: {"description": _ERR_INVALID_ROLE}}
_404 = {404: {"description": _ERR_USER_NOT_FOUND}}


def _aggregate_stats(logs: list[QueryLog]) -> dict:
    total_q = len(logs)
    total_tok = sum(int(r.total_tokens or 0) for r in logs)
    total_cost = sum(float(r.cost_estimate or 0.0) for r in logs)
    avg_latency = sum(float(r.latency_ms or 0.0) for r in logs) / total_q if total_q else 0.0

    daily_map: dict[str, dict] = {}
    monthly_map: dict[str, dict] = {}

    for log in logs:
        dt = log.created_at
        if dt is None:
            continue
        d_key = dt.strftime("%Y-%m-%d")
        m_key = dt.strftime("%Y-%m")
        tokens = int(log.total_tokens or 0)
        cost = float(log.cost_estimate or 0.0)

        if d_key not in daily_map:
            daily_map[d_key] = {"date": dt.strftime("%m/%d"), "tokens": 0, "queries": 0, "cost": 0.0}
        daily_map[d_key]["tokens"] += tokens
        daily_map[d_key]["queries"] += 1
        daily_map[d_key]["cost"] = round(daily_map[d_key]["cost"] + cost, 6)

        if m_key not in monthly_map:
            monthly_map[m_key] = {"month": dt.strftime("%b %y"), "tokens": 0, "queries": 0, "cost": 0.0}
        monthly_map[m_key]["tokens"] += tokens
        monthly_map[m_key]["queries"] += 1
        monthly_map[m_key]["cost"] = round(monthly_map[m_key]["cost"] + cost, 6)

    return {
        "total_queries": total_q,
        "total_tokens": total_tok,
        "total_cost": round(total_cost, 6),
        "avg_tokens_per_request": round(total_tok / total_q, 1) if total_q else 0,
        "avg_latency_ms": round(avg_latency, 2),
        "daily_usage": [v for _, v in sorted(daily_map.items())],
        "monthly_usage": [v for _, v in sorted(monthly_map.items())],
    }


# ── User management ────────────────────────────────────────────────────────────

@router.get("/users", response_model=list[UserAdminOut])
async def list_users_route(db: _DB, _: _MANAGER):
    rows = (await db.scalars(select(User).order_by(User.created_at.desc()))).all()
    return list(rows)


@router.put("/users/{user_id}/role", response_model=UserAdminOut, responses={400: {"description": _ERR_INVALID_ROLE}, 404: {"description": _ERR_USER_NOT_FOUND}})
async def update_user_role_route(user_id: int, payload: RoleUpdateRequest, db: _DB, _: _ADMIN):
    if payload.role not in _VALID_ROLES:
        raise HTTPException(status_code=400, detail=_ERR_INVALID_ROLE)
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail=_ERR_USER_NOT_FOUND)
    user.role = Role(payload.role)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/users/assign", response_model=UserAdminOut, responses=_400)
async def assign_user_role_route(payload: AssignRoleRequest, db: _DB, _: _ADMIN):
    if payload.role not in _VALID_ROLES:
        raise HTTPException(status_code=400, detail=_ERR_INVALID_ROLE)
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user:
        user.role = Role(payload.role)
    else:
        user = User(email=str(payload.email), role=Role(payload.role), is_active=False)
        db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=204, responses=_404)
async def delete_user_route(user_id: int, db: _DB, _: _ADMIN):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail=_ERR_USER_NOT_FOUND)
    await db.delete(user)
    await db.commit()


# ── Analytics ──────────────────────────────────────────────────────────────────

@router.get("/analytics")
async def analytics_route(db: _DB, _: _MANAGER):
    """Global analytics (all users) — manager/admin only."""
    logs = list(
        (await db.scalars(
            select(QueryLog).order_by(QueryLog.created_at.asc()).limit(2000)
        )).all()
    )
    return _aggregate_stats(logs)


@router.get("/analytics/me")
async def my_analytics_route(db: _DB, user: _CURRENT):
    """Personal analytics for the current user."""
    logs = list(
        (await db.scalars(
            select(QueryLog)
            .where(QueryLog.user_id == user.id)
            .order_by(QueryLog.created_at.desc())
            .limit(500)
        )).all()
    )
    return _aggregate_stats(logs)


@router.get("/analytics/users")
async def per_user_analytics_route(db: _DB, _: _MANAGER):
    """Per-user analytics breakdown — manager/admin only."""
    rows = list(
        (await db.scalars(
            select(User).where(User.is_active.is_(True)).order_by(User.created_at.desc())
        )).all()
    )
    result = []
    for u in rows:
        logs = list(
            (await db.scalars(
                select(QueryLog).where(QueryLog.user_id == u.id).limit(500)
            )).all()
        )
        stats = _aggregate_stats(logs)
        result.append({
            "user_id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role.value,
            **stats,
        })
    return result


# ── User activity (threads / messages / documents) ─────────────────────────────

_404_USER = {404: {"description": _ERR_USER_NOT_FOUND}}


@router.get("/users/{user_id}/threads", responses=_404_USER)
async def get_user_threads_route(user_id: int, db: _DB, _: _MANAGER):
    """Return all threads belonging to a user (manager/admin only)."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail=_ERR_USER_NOT_FOUND)
    rows = list(
        (await db.scalars(
            select(Thread)
            .where(Thread.user_id == user_id)
            .order_by(Thread.updated_at.desc())
        )).all()
    )
    return [
        {
            "id": t.id,
            "title": t.title,
            "message_count": t.message_count,
            "project_id": t.project_id,
            "created_at": t.created_at,
            "updated_at": t.updated_at,
        }
        for t in rows
    ]


@router.get("/users/{user_id}/threads/{thread_id}/messages", responses=_404_USER)
async def get_user_thread_messages_route(user_id: int, thread_id: str, db: _DB, _: _MANAGER):
    """Return all messages in a specific thread owned by a user (manager/admin only)."""
    thread = await db.get(Thread, thread_id)
    if not thread or thread.user_id != user_id:
        raise HTTPException(status_code=404, detail="Thread not found")
    rows = list(
        (await db.scalars(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.asc())
        )).all()
    )
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "attachments_json": m.attachments_json,
            "created_at": m.created_at,
        }
        for m in rows
    ]


@router.get("/users/{user_id}/documents", responses=_404_USER)
async def get_user_documents_route(user_id: int, db: _DB, _: _MANAGER):
    """Return all documents uploaded by a user (manager/admin only)."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail=_ERR_USER_NOT_FOUND)
    rows = list(
        (await db.scalars(
            select(Document)
            .where(Document.owner_id == user_id)
            .order_by(Document.created_at.desc())
        )).all()
    )
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "content_type": d.content_type,
            "status": d.status,
            "allowed_roles": d.allowed_roles,
            "created_at": d.created_at,
        }
        for d in rows
    ]


@router.get("/health")
async def health_check_route(db: _DB, _: _ADMIN):
    """System health check (admin only)."""
    from app.services.health_service import check_db, check_milvus, check_minio, check_redis

    db_ok = await check_db(db)
    redis_ok = check_redis()
    minio_ok = check_minio()
    milvus_status = check_milvus()

    overall_healthy = db_ok and redis_ok and minio_ok and milvus_status.get("healthy", False)

    return {
        "healthy": overall_healthy,
        "components": {
            "database": db_ok,
            "redis": redis_ok,
            "minio": minio_ok,
            "milvus": milvus_status,
        },
    }
