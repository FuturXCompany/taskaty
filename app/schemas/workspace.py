"""Workspace and membership schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from ..models.enums import WorkspaceRole
from .common import StrictModel, require_text


class WorkspaceCreate(StrictModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return require_text(value)


class WorkspaceUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None


class WorkspaceOut(StrictModel):
    id: uuid.UUID
    name: str
    description: str | None
    owner_id: uuid.UUID
    role: str
    member_count: int
    project_count: int
    created_at: datetime


class WorkspaceMemberOut(StrictModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    joined_at: datetime


class MemberInvite(StrictModel):
    email: str
    role: WorkspaceRole

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()


class MemberRoleUpdate(StrictModel):
    role: WorkspaceRole
