from datetime import datetime

from pydantic import BaseModel, EmailStr


class RoleUpdateRequest(BaseModel):
    role: str


class AssignRoleRequest(BaseModel):
    email: EmailStr
    role: str


class UserAdminOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str | None
    role: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True
