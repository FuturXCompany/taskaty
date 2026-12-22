from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Milestone,
    Project,
    Task,
    TaskAssignee,
    TaskStatus,
    TimeEntry,
    User,
    WorkspaceMember,
)
from ..models.base import as_utc, iso_utc, utcnow


def round_half_up(value, places: int) -> Decimal:
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _workspace_members(session: Session, workspace_id) -> list[tuple[WorkspaceMember, User]]:
    return list(
        session.execute(
            select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(User.display_name.asc(), User.id.asc())
        ).all()
    )


def build_workload(session: Session, project: Project, settings, now: datetime | None = None) -> dict:
    now = as_utc(now) or utcnow()
    horizon = now + timedelta(days=settings.upcoming_deadline_days)

    active_rows = session.execute(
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
        .where(Task.project_id == project.id, Task.status != TaskStatus.COMPLETED)
    ).all()
    tasks_by_user: dict = defaultdict(list)
    for row in active_rows:
        tasks_by_user[row.user_id].append(row)

    logged_rows = session.execute(
        select(TimeEntry.user_id, func.sum(TimeEntry.hours))
        .join(Task, Task.id == TimeEntry.task_id)
        .where(Task.project_id == project.id, Task.status != TaskStatus.COMPLETED)
        .group_by(TimeEntry.user_id)
    ).all()
    logged_by_user = {user_id: Decimal(total or 0) for user_id, total in logged_rows}

    members: list[dict] = []
    for membership, user in _workspace_members(session, project.workspace_id):
        rows = tasks_by_user.get(user.id, [])
        active_count = len(rows)
        assigned = sum(
            (Decimal(row.estimate_hours) for row in rows if row.estimate_hours is not None),
            Decimal("0"),
        )
        logged = logged_by_user.get(user.id, Decimal("0"))
        remaining = max(assigned - logged, Decimal("0"))
        capacity = Decimal(user.weekly_capacity_hours)
        ratio = round_half_up(assigned / capacity, 2) if active_count else Decimal("0.00")

        upcoming_rows = [
            row
            for row in rows
            if row.due_date is not None and now <= as_utc(row.due_date) <= horizon
        ]
        upcoming_rows.sort(key=lambda row: as_utc(row.due_date))
        upcoming = [
            {
                "task_id": str(row.id),
                "title": row.title,
                "due_date": iso_utc(row.due_date),
                "priority": row.priority,
                "status": row.status,
                "days_until_due": max(0, (as_utc(row.due_date).date() - now.date()).days),
            }
            for row in upcoming_rows[:5]
        ]

        members.append(
            {
                "user_id": str(user.id),
                "display_name": user.display_name,
                "email": user.email,
                "workspace_role": membership.role,
                "active_task_count": active_count,
                "assigned_estimated_hours": float(round_half_up(assigned, 2)),
                "logged_hours": float(round_half_up(logged, 2)),
                "remaining_estimated_hours": float(round_half_up(remaining, 2)),
                "weekly_capacity_hours": float(capacity),
                "capacity_ratio": float(ratio),
                "over_capacity": ratio > Decimal("1.00"),
                "upcoming_deadlines": upcoming,
            }
        )

    members.sort(key=lambda entry: (-entry["capacity_ratio"], entry["display_name"]))
    return {
        "project_id": str(project.id),
        "generated_at": iso_utc(now),
        "members": members,
    }


def bucket_definitions(period: str, count: int, today: date) -> list[tuple[datetime, datetime, str]]:
    buckets: list[tuple[datetime, datetime, str]] = []
    if period == "day":
        for offset in range(count - 1, -1, -1):
            day = today - timedelta(days=offset)
            start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            buckets.append((start, start + timedelta(days=1), day.isoformat()))
    elif period == "week":
        monday = today - timedelta(days=today.weekday())
        for offset in range(count - 1, -1, -1):
            day = monday - timedelta(weeks=offset)
            start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            iso = day.isocalendar()
            buckets.append((start, start + timedelta(days=7), f"{iso[0]}-W{iso[1]:02d}"))
    else:
        first = today.replace(day=1)
        for offset in range(count - 1, -1, -1):
            year = first.year
            month = first.month - offset
            while month <= 0:
                month += 12
                year -= 1
            start = datetime(year, month, 1, tzinfo=timezone.utc)
            next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
            end = datetime(next_year, next_month, 1, tzinfo=timezone.utc)
            buckets.append((start, end, f"{year:04d}-{month:02d}"))
    return buckets


def _series(tasks: list[Task], buckets: list[tuple[datetime, datetime, str]]) -> list[dict]:
    series: list[dict] = []
    for start, end, label in buckets:
        completed = 0
        pending = 0
        for task in tasks:
            completed_at = as_utc(task.completed_at)
            created_at = as_utc(task.created_at)
            if completed_at is not None and start <= completed_at < end:
                completed += 1
            if created_at is not None and created_at < end and (
                completed_at is None or completed_at >= end
            ):
                pending += 1
        series.append(
            {
                "bucket_start": start.date().isoformat(),
                "bucket_end": end.date().isoformat(),
                "label": label,
                "completed_count": completed,
                "pending_count": pending,
            }
        )
    return series


def build_velocity(
    session: Session,
    project: Project,
    *,
    period: str,
    bucket_count: int,
    now: datetime | None = None,
) -> dict:
    now = as_utc(now) or utcnow()
    buckets = bucket_definitions(period, bucket_count, now.date())
    tasks = list(session.scalars(select(Task).where(Task.project_id == project.id)).all())

    project_series = _series(tasks, buckets)
    completed_total = sum(bucket["completed_count"] for bucket in project_series)
    pending_total = project_series[-1]["pending_count"] if project_series else 0

    assigned_task_ids: dict = defaultdict(set)
    for task_id, user_id in session.execute(
        select(TaskAssignee.task_id, TaskAssignee.user_id)
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(Task.project_id == project.id)
    ).all():
        assigned_task_ids[user_id].add(task_id)

    members: list[dict] = []
    for _membership, user in _workspace_members(session, project.workspace_id):
        member_tasks = [task for task in tasks if task.id in assigned_task_ids.get(user.id, set())]
        series = _series(member_tasks, buckets)
        member_completed = sum(bucket["completed_count"] for bucket in series)
        member_pending = series[-1]["pending_count"] if series else 0
        members.append(
            {
                "user_id": str(user.id),
                "display_name": user.display_name,
                "buckets": series,
                "completed_total": member_completed,
                "pending_total": member_pending,
                "average_completed_per_bucket": float(
                    round_half_up(Decimal(member_completed) / Decimal(bucket_count), 2)
                ),
            }
        )

    return {
        "project_id": str(project.id),
        "period": period,
        "from_": buckets[0][0].date().isoformat(),
        "to": (buckets[-1][1] - timedelta(days=1)).date().isoformat(),
        "buckets": project_series,
        "project": {
            "completed_total": completed_total,
            "pending_total": pending_total,
            "average_completed_per_bucket": float(
                round_half_up(Decimal(completed_total) / Decimal(bucket_count), 2)
            ),
        },
        "members": members,
    }


def build_milestone_report(
    session: Session, project: Project, now: datetime | None = None
) -> dict:
    now = as_utc(now) or utcnow()
    milestones = list(
        session.scalars(
            select(Milestone)
            .where(Milestone.project_id == project.id)
            .order_by(Milestone.target_date.asc(), Milestone.created_at.asc())
        ).all()
    )
    tasks = list(session.scalars(select(Task).where(Task.project_id == project.id)).all())
    logged_by_task = {
        task_id: Decimal(total or 0)
        for task_id, total in session.execute(
            select(TimeEntry.task_id, func.sum(TimeEntry.hours))
            .join(Task, Task.id == TimeEntry.task_id)
            .where(Task.project_id == project.id)
            .group_by(TimeEntry.task_id)
        ).all()
    }

    entries: list[dict] = []
    for milestone in milestones:
        milestone_tasks = [task for task in tasks if task.milestone_id == milestone.id]
        total_weight = Decimal("0")
        weighted_progress = Decimal("0")
        estimated_hours = Decimal("0")
        logged_hours = Decimal("0")
        completed_count = 0

        for task in milestone_tasks:
            estimate = Decimal(task.estimate_hours) if task.estimate_hours is not None else Decimal("0")
            logged = logged_by_task.get(task.id, Decimal("0"))
            weight = estimate if estimate > 0 else Decimal("1.0")
            if task.status == TaskStatus.COMPLETED:
                progress = Decimal("1.0")
                completed_count += 1
            else:
                hours_component = Decimal("0")
                if estimate > 0:
                    hours_component = min(max(logged / estimate, Decimal("0")), Decimal("1"))
                progress = Decimal("0.5") * hours_component
            total_weight += weight
            weighted_progress += weight * progress
            estimated_hours += estimate
            logged_hours += logged

        if total_weight > 0:
            completion_percent = round_half_up(
                Decimal("100") * weighted_progress / total_weight, 1
            )
        else:
            completion_percent = Decimal("0.0")

        target_date = as_utc(milestone.target_date)
        entries.append(
            {
                "milestone_id": str(milestone.id),
                "title": milestone.title,
                "target_date": iso_utc(milestone.target_date),
                "task_count": len(milestone_tasks),
                "completed_task_count": completed_count,
                "total_weight": float(round_half_up(total_weight, 2)),
                "weighted_progress": float(round_half_up(weighted_progress, 2)),
                "completion_percent": float(completion_percent),
                "estimated_hours": float(round_half_up(estimated_hours, 2)),
                "logged_hours": float(round_half_up(logged_hours, 2)),
                "is_overdue": bool(target_date < now and completion_percent < Decimal("100.0")),
            }
        )

    return {
        "project_id": str(project.id),
        "generated_at": iso_utc(now),
        "milestones": entries,
    }
