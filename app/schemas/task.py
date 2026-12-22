from __future__ import annotations

import uuid

from pydantic import Field, field_validator
from pydantic_core import PydanticCustomError

from app.models.enums import TaskPriority, TaskStatus

from .common import ApiModel, ResponseModel, UtcDatetime


class TaskCreateRequest(ApiModel):
    title: str
    description: str | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    estimate_hours: float | None = None
    start_date: UtcDatetime | None = None
    due_date: UtcDatetime | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_ids: list[uuid.UUID] = Field(default_factory=list)
    status: None = None

    @field_validator("status", mode="before")
    @classmethod
    def _reject_status(cls, _value: object) -> object:
        raise PydanticCustomError(
            "status_not_allowed",
            "new tasks always start in todo; use PATCH /api/tasks/{id}/status to move a task",
        )


class TaskUpdateRequest(ApiModel):
    title: str | None = None
    description: str | None = None
    priority: TaskPriority | None = None
    estimate_hours: float | None = None
    start_date: UtcDatetime | None = None
    due_date: UtcDatetime | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_ids: list[uuid.UUID] | None = None
    status: None = None

    @field_validator("status", mode="before")
    @classmethod
    def _reject_status(cls, _value: object) -> object:
        raise PydanticCustomError(
            "status_not_allowed",
            "status is changed with PATCH /api/tasks/{id}/status",
        )


class TaskStatusUpdateRequest(ApiModel):
    status: TaskStatus
    note: str | None = None


class DependencyCreateRequest(ApiModel):
    depends_on_task_id: uuid.UUID


class AssigneeOut(ResponseModel):
    id: str
    display_name: str


class SubtaskSummaryOut(ResponseModel):
    id: str
    title: str
    status: TaskStatus
    priority: TaskPriority
    due_date: str | None
    is_overdue: bool
    assignees: list[AssigneeOut]


class AttachmentSummaryOut(ResponseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    created_at: str


class AttachmentOut(AttachmentSummaryOut):
    task_id: str
    uploaded_by: str


class TaskLinkOut(ResponseModel):
    id: str
    title: str
    status: TaskStatus
    priority: TaskPriority


class TaskDetailOut(ResponseModel):
    id: str
    project_id: str
    milestone_id: str | None
    milestone_title: str | None
    parent_task_id: str | None
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    estimate_hours: float | None
    logged_hours: float
    start_date: str | None
    due_date: str | None
    completed_at: str | None
    completed_by: str | None
    is_overdue: bool
    has_blocker: bool
    assignees: list[AssigneeOut]
    subtasks: list[SubtaskSummaryOut]
    prerequisites: list[TaskLinkOut]
    dependents: list[TaskLinkOut]
    attachments: list[AttachmentSummaryOut]
    comment_count: int
    created_by: str
    created_at: str
    updated_at: str


class TaskCardOut(ResponseModel):
    id: str
    project_id: str
    title: str
    status: TaskStatus
    priority: TaskPriority
    start_date: str
    due_date: str | None
    is_overdue: bool
    assignees: list[AssigneeOut]
    milestone_id: str | None
    milestone_title: str | None
    estimate_hours: float | None
    logged_hours: float
    subtask_count: int
    completed_subtask_count: int
    subtasks: list[SubtaskSummaryOut]
    attachment_count: int
    attachments: list[AttachmentSummaryOut]
    comment_count: int
    has_blocker: bool


class BoardColumnOut(ResponseModel):
    status: TaskStatus
    title: str
    count: int
    tasks: list[TaskCardOut]


class BoardOut(ResponseModel):
    project_id: str
    generated_at: str
    columns: list[BoardColumnOut]
