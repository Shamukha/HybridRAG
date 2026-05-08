"""
Team access resolution.

Two helpers used by RAG retrieval:
  - accessible_team_doc_ids(user_id) → docs the user can retrieve from via teams,
    EXCLUDING any (team, doc) pair the user is restricted from.
  - is_doc_restricted_for(user_id, document_id) → True if a TeamRestriction blocks
    this user from this doc in any team.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TeamDocument, TeamMember, TeamRestriction


async def accessible_team_doc_ids(session: AsyncSession, user_id: int) -> list[int]:
    """All document IDs the user can retrieve from through team membership.

    A user gets access if they are a TeamMember and the doc is in TeamDocument
    for that team — minus any TeamRestriction(team_id, user_id, doc_id).
    """
    member_team_ids_subq = (
        select(TeamMember.team_id).where(TeamMember.user_id == user_id).subquery()
    )

    # All (team_id, document_id) pairs visible to this user via membership
    visible = (
        await session.execute(
            select(TeamDocument.team_id, TeamDocument.document_id)
            .where(TeamDocument.team_id.in_(select(member_team_ids_subq.c.team_id)))
        )
    ).all()
    if not visible:
        return []

    # Restrictions specific to this user
    restricted_pairs = set(
        (
            await session.execute(
                select(TeamRestriction.team_id, TeamRestriction.document_id)
                .where(TeamRestriction.user_id == user_id)
            )
        ).all()
    )

    allowed_doc_ids = {
        doc_id for team_id, doc_id in visible if (team_id, doc_id) not in restricted_pairs
    }
    return list(allowed_doc_ids)


async def restricted_doc_ids_for(session: AsyncSession, user_id: int) -> set[int]:
    """Doc IDs the user is restricted from in any team they're a member of."""
    rows = (
        await session.execute(
            select(TeamRestriction.document_id).where(TeamRestriction.user_id == user_id)
        )
    ).all()
    return {r[0] for r in rows}
