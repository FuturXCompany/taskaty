"""Project and milestone schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from .common import StrictModel, require_text


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    target_deadline: datetime | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return require_text(value)


class ProjectUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    target_deadline: datetime | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None


class MilestoneCreate(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    target_date: datetime

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return require_text(value)


class MilestoneUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    target_date: datetime | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None


class MilestoneOut(StrictModel):
    id: uuid.UUID
    title: str
    target_date: datetime
    task_count: int


class ProjectSummary(StrictModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    target_deadline: datetime | None
    task_count: int
    completed_task_count: int
    created_at: datetime


class ProjectOut(ProjectSummary):
    milestones: list[MilestoneOut]
