"""Task, board and view schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from ..models.enums import TaskPriority, TaskStatus
from .common import StrictModel, require_text
from .user import UserBrief

STATUS_CREATE_MESSAGE = (
    "new tasks always start in todo; use PATCH /api/tasks/{id}/status to move a task"
)
STATUS_UPDATE_MESSAGE = "status is changed with PATCH /api/tasks/{id}/status"


class TaskCreate(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    estimate_hours: float | None = Field(default=None, ge=0)
    start_date: datetime | None = None
    due_date: datetime | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_ids: list[uuid.UUID] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _reject_status(cls, data):
        if isinstance(data, dict) and "status" in data:
            raise PydanticCustomError("status_not_allowed", STATUS_CREATE_MESSAGE)
        return data

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return require_text(value)


class TaskUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    priority: TaskPriority | None = None
    estimate_hours: float | None = Field(default=None, ge=0)
    start_date: datetime | None = None
    due_date: datetime | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_ids: list[uuid.UUID] | None = None

    @model_validator(mode="before")
    @classmethod
    def _reject_status(cls, data):
        if isinstance(data, dict) and "status" in data:
            raise PydanticCustomError("status_not_allowed", STATUS_UPDATE_MESSAGE)
        return data

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None


class TaskStatusUpdate(StrictModel):
    status: TaskStatus
    note: str | None = Field(default=None, max_length=500)


class DependencyCreate(StrictModel):
    depends_on_task_id: uuid.UUID


class AttachmentBrief(StrictModel):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class AttachmentOut(AttachmentBrief):
    task_id: uuid.UUID
    uploaded_by: uuid.UUID


class SubtaskSummary(StrictModel):
    id: uuid.UUID
    title: str
    status: str
    priority: str
    due_date: datetime | None
    is_overdue: bool
    assignees: list[UserBrief]


class DependencyRef(StrictModel):
    id: uuid.UUID
    title: str
    status: str
    priority: str


class TaskCard(StrictModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    status: str
    priority: str
    start_date: datetime
    due_date: datetime | None
    is_overdue: bool
    assignees: list[UserBrief]
    milestone_id: uuid.UUID | None
    milestone_title: str | None
    estimate_hours: float | None
    logged_hours: float
    subtask_count: int
    completed_subtask_count: int
    subtasks: list[SubtaskSummary]
    attachment_count: int
    attachments: list[AttachmentBrief]
    comment_count: int
    has_blocker: bool


class TaskDetail(StrictModel):
    id: uuid.UUID
    project_id: uuid.UUID
    milestone_id: uuid.UUID | None
    milestone_title: str | None
    parent_task_id: uuid.UUID | None
    title: str
    description: str | None
    status: str
    priority: str
    estimate_hours: float | None
    logged_hours: float
    start_date: datetime | None
    due_date: datetime | None
    completed_at: datetime | None
    completed_by: uuid.UUID | None
    is_overdue: bool
    has_blocker: bool
    assignees: list[UserBrief]
    subtasks: list[SubtaskSummary]
    prerequisites: list[DependencyRef]
    dependents: list[DependencyRef]
    attachments: list[AttachmentBrief]
    comment_count: int
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class BoardColumn(StrictModel):
    status: str
    title: str
    count: int
    tasks: list[TaskCard]


class Board(StrictModel):
    project_id: uuid.UUID
    generated_at: datetime
    columns: list[BoardColumn]
