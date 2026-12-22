from __future__ import annotations

from pydantic import EmailStr

from app.models.enums import WorkspaceRole

from .common import ApiModel, ResponseModel


class WorkspaceCreateRequest(ApiModel):
    name: str
    description: str | None = None


class WorkspaceUpdateRequest(ApiModel):
    name: str | None = None
    description: str | None = None


class WorkspaceOut(ResponseModel):
    id: str
    name: str
    description: str | None
    owner_id: str
    role: WorkspaceRole
    member_count: int
    project_count: int
    created_at: str


class WorkspaceMemberOut(ResponseModel):
    user_id: str
    email: str
    display_name: str
    role: WorkspaceRole
    joined_at: str


class MemberInviteRequest(ApiModel):
    email: EmailStr
    role: WorkspaceRole


class MemberRoleUpdateRequest(ApiModel):
    role: WorkspaceRole
