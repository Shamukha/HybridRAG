from datetime import datetime

from pydantic import BaseModel, HttpUrl


class URLIngestRequest(BaseModel):
    url: HttpUrl
    allowed_roles: list[str] | None = None


class TextIngestRequest(BaseModel):
    content: str
    filename: str
    allowed_roles: list[str] | None = None


class UpdatePermissionsRequest(BaseModel):
    allowed_roles: list[str]


class DocumentOut(BaseModel):
    id: int
    filename: str
    content_type: str
    allowed_roles: list[str]
    status: str = "pending"
    celery_task_id: str | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class IngestTaskOut(BaseModel):
    task_id: str
    status: str
    result: dict | None = None
