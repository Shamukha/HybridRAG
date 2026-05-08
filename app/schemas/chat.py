from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    document_id: int
    filename: str
    chunk_id: str
    snippet: str
    score: float


class ChatRequest(BaseModel):
    message: str
    attachments: list[dict] | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    thread_id: str
    suggestions: list[str] = Field(default_factory=list)


class CreateThreadRequest(BaseModel):
    title: str = "New Chat"
    project_id: str | None = None


class ThreadOut(BaseModel):
    id: str
    title: str
    project_id: str | None = None
    team_id: str | None = None
    summary: str | None = None
    summary_updated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectCreate(BaseModel):
    name: str = "New Project"
    description: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    instructions: str | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str | None = None
    summary: str | None = None
    summary_updated_at: datetime | None = None
    instructions: str | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectSummaryOut(BaseModel):
    project_id: str
    summary: str | None
    summary_updated_at: datetime | None


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    citations_json: list[dict] | None
    attachments_json: list[dict] | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1]
    comment: str | None = None


class FeedbackOut(BaseModel):
    id: int
    message_id: int
    rating: int
    comment: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class ThreadSummaryOut(BaseModel):
    thread_id: str
    summary: str | None
    summary_updated_at: datetime | None
