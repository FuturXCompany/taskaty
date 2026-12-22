from __future__ import annotations

from pydantic import ConfigDict, Field

from app.models.enums import TaskPriority, TaskStatus, WorkspaceRole

from .common import ResponseModel


class UpcomingDeadlineOut(ResponseModel):
    task_id: str
    title: str
    due_date: str
    priority: TaskPriority
    status: TaskStatus
    days_until_due: int


class WorkloadMemberOut(ResponseModel):
    user_id: str
    display_name: str
    email: str
    workspace_role: WorkspaceRole
    active_task_count: int
    assigned_estimated_hours: float
    logged_hours: float
    remaining_estimated_hours: float
    weekly_capacity_hours: float
    capacity_ratio: float
    over_capacity: bool
    upcoming_deadlines: list[UpcomingDeadlineOut]


class WorkloadReportOut(ResponseModel):
    project_id: str
    generated_at: str
    members: list[WorkloadMemberOut]


class VelocityBucketOut(ResponseModel):
    bucket_start: str
    bucket_end: str
    label: str
    completed_count: int
    pending_count: int


class VelocityProjectOut(ResponseModel):
    completed_total: int
    pending_total: int
    average_completed_per_bucket: float


class VelocityMemberOut(ResponseModel):
    user_id: str
    display_name: str
    buckets: list[VelocityBucketOut]
    completed_total: int
    pending_total: int
    average_completed_per_bucket: float


class VelocityReportOut(ResponseModel):
    model_config = ConfigDict(populate_by_name=True)

    project_id: str
    period: str
    from_: str = Field(alias="from")
    to: str
    buckets: list[VelocityBucketOut]
    project: VelocityProjectOut
    members: list[VelocityMemberOut]


class MilestoneProgressOut(ResponseModel):
    milestone_id: str
    title: str
    target_date: str
    task_count: int
    completed_task_count: int
    total_weight: float
    weighted_progress: float
    completion_percent: float
    estimated_hours: float
    logged_hours: float
    is_overdue: bool


class MilestoneReportOut(ResponseModel):
    project_id: str
    generated_at: str
    milestones: list[MilestoneProgressOut]


class StatusReportWindowOut(ResponseModel):
    since: str
    until: str


class StatusReportSummaryOut(ResponseModel):
    completed_count: int
    delayed_count: int
    blocker_count: int
    total_estimated_hours: float
    total_logged_hours: float


class StatusReportCompletedRowOut(ResponseModel):
    task_id: str
    title: str
    milestone: str | None
    assignees: list[str]
    completed_at: str
    logged_hours: float


class StatusReportDelayedRowOut(ResponseModel):
    task_id: str
    title: str
    milestone: str | None
    assignees: list[str]
    due_date: str
    days_overdue: int
    status: TaskStatus
    priority: TaskPriority


class StatusReportBlockerRowOut(ResponseModel):
    comment_id: str
    task_id: str
    task_title: str
    author: str
    body: str
    created_at: str


class StatusReportOut(ResponseModel):
    project_id: str
    project_name: str
    generated_at: str
    window: StatusReportWindowOut
    summary: StatusReportSummaryOut
    completed: list[StatusReportCompletedRowOut]
    delayed: list[StatusReportDelayedRowOut]
    blockers: list[StatusReportBlockerRowOut]
