"""Analytics and status-report schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import ConfigDict, Field

from .common import StrictModel


class UpcomingDeadline(StrictModel):
    task_id: uuid.UUID
    title: str
    due_date: datetime
    priority: str
    status: str
    days_until_due: int


class WorkloadMember(StrictModel):
    user_id: uuid.UUID
    display_name: str
    email: str
    workspace_role: str
    active_task_count: int
    assigned_estimated_hours: float
    logged_hours: float
    remaining_estimated_hours: float
    weekly_capacity_hours: float
    capacity_ratio: float
    over_capacity: bool
    upcoming_deadlines: list[UpcomingDeadline]


class WorkloadReport(StrictModel):
    project_id: uuid.UUID
    generated_at: datetime
    members: list[WorkloadMember]


class VelocityBucket(StrictModel):
    bucket_start: date
    bucket_end: date
    label: str
    completed_count: int
    pending_count: int


class VelocityTotals(StrictModel):
    completed_total: int
    pending_total: int
    average_completed_per_bucket: float


class VelocityMember(StrictModel):
    user_id: uuid.UUID
    display_name: str
    buckets: list[VelocityBucket]
    completed_total: int
    pending_total: int
    average_completed_per_bucket: float


class VelocityReport(StrictModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    project_id: uuid.UUID
    period: str
    from_date: date = Field(alias="from")
    to_date: date = Field(alias="to")
    buckets: list[VelocityBucket]
    project: VelocityTotals
    members: list[VelocityMember]


class MilestoneProgress(StrictModel):
    milestone_id: uuid.UUID
    title: str
    target_date: datetime
    task_count: int
    completed_task_count: int
    total_weight: float
    weighted_progress: float
    completion_percent: float
    estimated_hours: float
    logged_hours: float
    is_overdue: bool


class MilestoneReport(StrictModel):
    project_id: uuid.UUID
    generated_at: datetime
    milestones: list[MilestoneProgress]


class ReportWindow(StrictModel):
    since: datetime
    until: datetime


class ReportSummary(StrictModel):
    completed_count: int
    delayed_count: int
    blocker_count: int
    total_estimated_hours: float
    total_logged_hours: float


class CompletedTaskRow(StrictModel):
    task_id: uuid.UUID
    title: str
    milestone: str | None
    assignees: list[str]
    completed_at: datetime
    logged_hours: float


class DelayedTaskRow(StrictModel):
    task_id: uuid.UUID
    title: str
    milestone: str | None
    assignees: list[str]
    due_date: datetime
    days_overdue: int
    status: str
    priority: str


class BlockerRow(StrictModel):
    comment_id: uuid.UUID
    task_id: uuid.UUID
    task_title: str
    author: str
    body: str
    created_at: datetime


class StatusReport(StrictModel):
    project_id: uuid.UUID
    project_name: str
    generated_at: datetime
    window: ReportWindow
    summary: ReportSummary
    completed: list[CompletedTaskRow]
    delayed: list[DelayedTaskRow]
    blockers: list[BlockerRow]
