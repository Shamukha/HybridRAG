from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr


class TeamCreate(BaseModel):
    name: str
    description: str | None = None


class TeamMemberOut(BaseModel):
    user_id: int
    email: str
    full_name: str | None = None
    added_at: datetime

    class Config:
        from_attributes = True


class TeamDocumentOut(BaseModel):
    document_id: int
    filename: str
    status: str
    added_at: datetime
    restricted: bool = False  # True if the requesting user is restricted from this doc

    class Config:
        from_attributes = True


class TeamOut(BaseModel):
    id: str
    name: str
    description: str | None = None
    manager_id: int
    created_at: datetime
    member_count: int = 0
    document_count: int = 0

    class Config:
        from_attributes = True


class TeamDetailOut(TeamOut):
    members: list[TeamMemberOut] = []
    documents: list[TeamDocumentOut] = []


class AddMemberRequest(BaseModel):
    email: EmailStr


class RestrictionRequest(BaseModel):
    user_id: int
    document_id: int


class MyAccessOut(BaseModel):
    """What documents the requesting user can retrieve from, with the source."""
    own_documents: list[TeamDocumentOut] = []
    team_documents: list[TeamDocumentOut] = []  # restricted docs are flagged
