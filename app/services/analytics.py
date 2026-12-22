"""Workload, velocity and milestone-progress computations."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import as_utc, utcnow
from ..models import Milestone, Project, Task, TaskAssignee, TaskStatus, TimeEntry, User, WorkspaceMember
from ..schemas.analytics import (
    MilestoneProgress,
    MilestoneReport,
    UpcomingDeadline,
    VelocityBucket,
    VelocityMember,
    VelocityReport,
    VelocityTotals,
    WorkloadMember,
    WorkloadReport,
)
from .numbers import round_half_up, to_decimal


def _workspace_members(session: Session, workspace_id: uuid.UUID):
    return session.execute(
        select(User, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(User.display_name.asc())
    ).all()


def workload_report(
    session: Session, project: Project, settings: Settings, now: datetime | None = None
) -> WorkloadReport:
    now = now or utcnow()
    members = _workspace_members(session, project.workspace_id)

    task_rows = session.execute(
        select(
            TaskAssignee.user_id,
            Task.id,
            Task.title,
            Task.estimate_hours,
            Task.due_date,
            Task.priority,
            Task.status,
        )
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(Task.project_id == project.id, Task.status != TaskStatus.COMPLETED.value)
    ).all()
    tasks_by_user: dict[uuid.UUID, list] = defaultdict(list)
    for row in task_rows:
        tasks_by_user[row.user_id].append(row)

    logged_rows = session.execute(
        select(TimeEntry.user_id, func.coalesce(func.sum(TimeEntry.hours), 0))
        .join(Task, Task.id == TimeEntry.task_id)
        .where(Task.project_id == project.id, Task.status != TaskStatus.COMPLETED.value)
        .group_by(TimeEntry.user_id)
    ).all()
    logged_by_user = {user_id: to_decimal(hours) for user_id, hours in logged_rows}

    horizon = now + timedelta(days=settings.upcoming_deadline_days)
    entries: list[WorkloadMember] = []
    for user, workspace_role in members:
        active = tasks_by_user.get(user.id, [])
        assigned = round_half_up(sum((to_decimal(row.estimate_hours) for row in active), Decimal("0")), 2)
        logged = round_half_up(logged_by_user.get(user.id, Decimal("0")), 2)
        remaining = round_half_up(max(assigned - logged, Decimal("0")), 2)
        capacity = to_decimal(user.weekly_capacity_hours)
        ratio = round_half_up(assigned / capacity, 2) if active else Decimal("0.00")

        upcoming: list[tuple[datetime, object]] = []
        for row in active:
            due = as_utc(row.due_date)
            if due is None or due < now or due > horizon:
                continue
            upcoming.append((due, row))
        upcoming.sort(key=lambda item: item[0])

        entries.append(
            WorkloadMember(
                user_id=user.id,
                display_name=user.display_name,
                email=user.email,
                workspace_role=workspace_role,
                active_task_count=len(active),
                assigned_estimated_hours=float(assigned),
                logged_hours=float(logged),
                remaining_estimated_hours=float(remaining),
                weekly_capacity_hours=float(capacity),
                capacity_ratio=float(ratio),
                over_capacity=ratio > Decimal("1.0"),
                upcoming_deadlines=[
                    UpcomingDeadline(
                        task_id=row.id,
                        title=row.title,
                        due_date=due,
                        priority=row.priority,
                        status=row.status,
                        days_until_due=max(0, (due.date() - now.date()).days),
                    )
                    for due, row in upcoming[:5]
                ],
            )
        )

    entries.sort(key=lambda member: (-member.capacity_ratio, member.display_name.lower()))
    return WorkloadReport(project_id=project.id, generated_at=now, members=entries)


def _bucket_bounds(period: str, count: int, today: date) -> list[tuple[date, date, str]]:
    buckets: list[tuple[date, date, str]] = []
    if period == "day":
        for offset in range(count - 1, -1, -1):
            start = today - timedelta(days=offset)
            buckets.append((start, start + timedelta(days=1), start.isoformat()))
    elif period == "week":
        current_monday = today - timedelta(days=today.weekday())
        for offset in range(count - 1, -1, -1):
            start = current_monday - timedelta(weeks=offset)
            end = start + timedelta(days=7)
            iso_year, iso_week, _ = start.isocalendar()
            buckets.append((start, end, f"{iso_year}-W{iso_week:02d}"))
    else:
        year, month = today.year, today.month
        starts: list[date] = []
        for _ in range(count):
            starts.append(date(year, month, 1))
            month -= 1
            if month == 0:
                month = 12
                year -= 1
        starts.reverse()
        for start in starts:
            if start.month == 12:
                end = date(start.year + 1, 1, 1)
            else:
                end = date(start.year, start.month + 1, 1)
            buckets.append((start, end, f"{start.year:04d}-{start.month:02d}"))
    return buckets


def _bucket_datetimes(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, time.min, tzinfo=timezone.utc),
        datetime.combine(end, time.min, tzinfo=timezone.utc),
    )


def _counts(rows, start_dt: datetime, end_dt: datetime) -> tuple[int, int]:
    completed = 0
    pending = 0
    for row in rows:
        completed_at = as_utc(row.completed_at)
        created_at = as_utc(row.created_at)
        if completed_at is not None and start_dt <= completed_at < end_dt:
            completed += 1
        if created_at < end_dt and (completed_at is None or completed_at >= end_dt):
            pending += 1
    return completed, pending


def velocity_report(
    session: Session, project: Project, period: str, bucket_count: int, now: datetime | None = None
) -> VelocityReport:
    now = now or utcnow()
    bounds = _bucket_bounds(period, bucket_count, now.date())

    task_rows = list(
        session.execute(
            select(Task.id, Task.created_at, Task.completed_at).where(Task.project_id == project.id)
        ).all()
    )
    assignee_rows = session.execute(
        select(TaskAssignee.task_id, TaskAssignee.user_id)
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(Task.project_id == project.id)
    ).all()
    assignees_by_task: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for task_id, user_id in assignee_rows:
        assignees_by_task[task_id].add(user_id)

    window_start_dt, _ = _bucket_datetimes(bounds[0][0], bounds[0][1])
    _, window_end_dt = _bucket_datetimes(bounds[-1][0], bounds[-1][1])

    def series(rows) -> tuple[list[VelocityBucket], int, int]:
        buckets: list[VelocityBucket] = []
        for start, end, label in bounds:
            start_dt, end_dt = _bucket_datetimes(start, end)
            completed, pending = _counts(rows, start_dt, end_dt)
            buckets.append(
                VelocityBucket(
                    bucket_start=start,
                    bucket_end=end,
                    label=label,
                    completed_count=completed,
                    pending_count=pending,
                )
            )
        completed_total = sum(
            1
            for row in rows
            if row.completed_at is not None and window_start_dt <= as_utc(row.completed_at) < window_end_dt
        )
        pending_total = sum(
            1
            for row in rows
            if as_utc(row.created_at) < window_end_dt
            and (row.completed_at is None or as_utc(row.completed_at) >= window_end_dt)
        )
        return buckets, completed_total, pending_total

    project_buckets, completed_total, pending_total = series(task_rows)

    members: list[VelocityMember] = []
    for user, _role in _workspace_members(session, project.workspace_id):
        member_rows = [row for row in task_rows if user.id in assignees_by_task.get(row.id, set())]
        member_buckets, member_completed, member_pending = series(member_rows)
        members.append(
            VelocityMember(
                user_id=user.id,
                display_name=user.display_name,
                buckets=member_buckets,
                completed_total=member_completed,
                pending_total=member_pending,
                average_completed_per_bucket=float(
                    round_half_up(Decimal(member_completed) / Decimal(bucket_count), 2)
                ),
            )
        )

    return VelocityReport(
        project_id=project.id,
        period=period,
        from_date=bounds[0][0],
        to_date=bounds[-1][1] - timedelta(days=1),
        buckets=project_buckets,
        project=VelocityTotals(
            completed_total=completed_total,
            pending_total=pending_total,
            average_completed_per_bucket=float(
                round_half_up(Decimal(completed_total) / Decimal(bucket_count), 2)
            ),
        ),
        members=members,
    )


def milestone_report(session: Session, project: Project, now: datetime | None = None) -> MilestoneReport:
    now = now or utcnow()
    milestones = list(
        session.scalars(
            select(Milestone)
            .where(Milestone.project_id == project.id)
            .order_by(Milestone.target_date.asc(), Milestone.created_at.asc())
        ).all()
    )
    task_rows = session.execute(
        select(Task.id, Task.milestone_id, Task.status, Task.estimate_hours).where(
            Task.project_id == project.id, Task.milestone_id.is_not(None)
        )
    ).all()
    logged_rows = session.execute(
        select(TimeEntry.task_id, func.coalesce(func.sum(TimeEntry.hours), 0))
        .join(Task, Task.id == TimeEntry.task_id)
        .where(Task.project_id == project.id)
        .group_by(TimeEntry.task_id)
    ).all()
    logged_by_task = {task_id: to_decimal(hours) for task_id, hours in logged_rows}
    tasks_by_milestone: dict[uuid.UUID, list] = defaultdict(list)
    for row in task_rows:
        tasks_by_milestone[row.milestone_id].append(row)

    entries: list[MilestoneProgress] = []
    for milestone in milestones:
        tasks = tasks_by_milestone.get(milestone.id, [])
        total_weight = Decimal("0")
        weighted = Decimal("0")
        estimated = Decimal("0")
        logged = Decimal("0")
        completed_count = 0
        for row in tasks:
            estimate = to_decimal(row.estimate_hours)
            task_logged = logged_by_task.get(row.id, Decimal("0"))
            weight = estimate if estimate > 0 else Decimal("1.0")
            if row.status == TaskStatus.COMPLETED.value:
                progress = Decimal("1.0")
                completed_count += 1
            else:
                hours_component = Decimal("0")
                if estimate > 0:
                    hours_component = min(max(task_logged / estimate, Decimal("0")), Decimal("1"))
                progress = Decimal("0.5") * hours_component
            total_weight += weight
            weighted += weight * progress
            estimated += estimate
            logged += task_logged

        percent = (
            round_half_up(Decimal("100") * weighted / total_weight, 1) if total_weight > 0 else Decimal("0.0")
        )
        target = as_utc(milestone.target_date)
        entries.append(
            MilestoneProgress(
                milestone_id=milestone.id,
                title=milestone.title,
                target_date=target,
                task_count=len(tasks),
                completed_task_count=completed_count,
                total_weight=float(round_half_up(total_weight, 2)),
                weighted_progress=float(round_half_up(weighted, 2)),
                completion_percent=float(percent),
                estimated_hours=float(round_half_up(estimated, 2)),
                logged_hours=float(round_half_up(logged, 2)),
                is_overdue=bool(target < now and percent < Decimal("100.0")),
            )
        )
    return MilestoneReport(project_id=project.id, generated_at=now, milestones=entries)
