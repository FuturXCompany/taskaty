"""Comment and approval schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from .common import StrictModel, require_text
from .user import UserBrief


class CommentCreate(StrictModel):
    body: str = Field(min_length=1, max_length=5000)
    is_blocker: bool = False

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        return require_text(value, "must not be empty")


class CommentOut(StrictModel):
    id: uuid.UUID
    task_id: uuid.UUID
    author: UserBrief
    body: str
    is_blocker: bool
    mentions: list[UserBrief]
    created_at: datetime


class ApprovalCreate(StrictModel):
    note: str | None = Field(default=None, max_length=500)
