from __future__ import annotations

from .common import ApiModel, ResponseModel, UtcDatetime


class ProjectCreateRequest(ApiModel):
    name: str
    description: str | None = None
    target_deadline: UtcDatetime | None = None


class ProjectUpdateRequest(ApiModel):
    name: str | None = None
    description: str | None = None
    target_deadline: UtcDatetime | None = None


class MilestoneCreateRequest(ApiModel):
    title: str
    target_date: UtcDatetime


class MilestoneUpdateRequest(ApiModel):
    title: str | None = None
    target_date: UtcDatetime | None = None


class MilestoneOut(ResponseModel):
    id: str
    title: str
    target_date: str
    task_count: int


class ProjectSummaryOut(ResponseModel):
    id: str
    workspace_id: str
    name: str
    description: str | None
    target_deadline: str | None
    task_count: int
    completed_task_count: int
    created_at: str


class ProjectOut(ProjectSummaryOut):
    milestones: list[MilestoneOut]
