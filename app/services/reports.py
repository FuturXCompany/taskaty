"""Status report assembly and CSV serialisation."""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import Comment, Milestone, Project, Task, TaskAssignee, TaskStatus, TimeEntry, User
from ..schemas.analytics import (
    BlockerRow,
    CompletedTaskRow,
    DelayedTaskRow,
    ReportSummary,
    ReportWindow,
    StatusReport,
)
from .numbers import round_half_up, to_decimal

CSV_HEADER = [
    "section",
    "task_id",
    "title",
    "status",
    "priority",
    "assignees",
    "due_date",
    "completed_at",
    "estimate_hours",
    "logged_hours",
    "milestone",
    "detail",
]


@dataclass
class TaskRow:
    task_id: uuid.UUID
    title: str
    status: str
    priority: str
    due_date: datetime | None
    completed_at: datetime | None
    estimate_hours: Decimal | None
    logged_hours: Decimal
    milestone: str | None
    assignees: list[str]


@dataclass
class BlockerData:
    comment_id: uuid.UUID
    author: str
    body: str
    created_at: datetime
    task: TaskRow


@dataclass
class ReportData:
    project_id: uuid.UUID
    project_name: str
    generated_at: datetime
    since: datetime
    until: datetime
    completed: list[TaskRow] = field(default_factory=list)
    delayed: list[tuple[TaskRow, int]] = field(default_factory=list)
    blockers: list[BlockerData] = field(default_factory=list)
    total_estimated_hours: Decimal = Decimal("0")
    total_logged_hours: Decimal = Decimal("0")


def project_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]
    return slug or "project"


def _task_rows(session: Session, project_id: uuid.UUID) -> dict[uuid.UUID, TaskRow]:
    rows = session.execute(
        select(
            Task.id,
            Task.title,
            Task.status,
            Task.priority,
            Task.due_date,
            Task.completed_at,
            Task.estimate_hours,
            Task.milestone_id,
        ).where(Task.project_id == project_id)
    ).all()

    logged_rows = session.execute(
        select(TimeEntry.task_id, func.coalesce(func.sum(TimeEntry.hours), 0))
        .join(Task, Task.id == TimeEntry.task_id)
        .where(Task.project_id == project_id)
        .group_by(TimeEntry.task_id)
    ).all()
    logged_by_task = {task_id: round_half_up(to_decimal(hours), 2) for task_id, hours in logged_rows}

    assignee_rows = session.execute(
        select(TaskAssignee.task_id, User.display_name)
        .join(User, User.id == TaskAssignee.user_id)
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(Task.project_id == project_id)
        .order_by(User.display_name.asc())
    ).all()
    assignees_by_task: dict[uuid.UUID, list[str]] = defaultdict(list)
    for task_id, display_name in assignee_rows:
        assignees_by_task[task_id].append(display_name)

    milestone_titles = dict(
        session.execute(select(Milestone.id, Milestone.title).where(Milestone.project_id == project_id)).all()
    )

    result: dict[uuid.UUID, TaskRow] = {}
    for row in rows:
        result[row.id] = TaskRow(
            task_id=row.id,
            title=row.title,
            status=row.status,
            priority=row.priority,
            due_date=as_utc(row.due_date),
            completed_at=as_utc(row.completed_at),
            estimate_hours=row.estimate_hours,
            logged_hours=logged_by_task.get(row.id, Decimal("0.00")),
            milestone=milestone_titles.get(row.milestone_id) if row.milestone_id else None,
            assignees=assignees_by_task.get(row.id, []),
        )
    return result


def build_report_data(
    session: Session,
    project: Project,
    since: datetime | None = None,
    until: datetime | None = None,
    now: datetime | None = None,
) -> ReportData:
    now = now or utcnow()
    window_until = as_utc(until) or now
    window_since = as_utc(since) or (window_until - timedelta(days=7))

    rows = _task_rows(session, project.id)
    data = ReportData(
        project_id=project.id,
        project_name=project.name,
        generated_at=now,
        since=window_since,
        until=window_until,
    )

    for row in rows.values():
        data.total_estimated_hours += to_decimal(row.estimate_hours)
        data.total_logged_hours += row.logged_hours

    data.completed = sorted(
        (
            row
            for row in rows.values()
            if row.status == TaskStatus.COMPLETED.value
            and row.completed_at is not None
            and window_since <= row.completed_at <= window_until
        ),
        key=lambda row: (row.completed_at, str(row.task_id)),
    )

    delayed = [
        row
        for row in rows.values()
        if row.status != TaskStatus.COMPLETED.value and row.due_date is not None and row.due_date < now
    ]
    delayed.sort(key=lambda row: (row.due_date, str(row.task_id)))
    data.delayed = [
        (row, max(0, (now.date() - row.due_date.date()).days)) for row in delayed
    ]

    blocker_rows = session.execute(
        select(Comment.id, Comment.task_id, Comment.body, Comment.created_at, User.display_name)
        .join(Task, Task.id == Comment.task_id)
        .join(User, User.id == Comment.author_id)
        .where(
            Task.project_id == project.id,
            Comment.is_blocker.is_(True),
            Comment.created_at >= window_since,
            Comment.created_at <= window_until,
            Task.status != TaskStatus.COMPLETED.value,
        )
        .order_by(Comment.created_at.desc(), Comment.id.desc())
    ).all()
    for row in blocker_rows:
        task_row = rows.get(row.task_id)
        if task_row is None:  # pragma: no cover - defensive
            continue
        data.blockers.append(
            BlockerData(
                comment_id=row.id,
                author=row.display_name,
                body=row.body,
                created_at=as_utc(row.created_at),
                task=task_row,
            )
        )
    return data


def to_status_report(data: ReportData) -> StatusReport:
    return StatusReport(
        project_id=data.project_id,
        project_name=data.project_name,
        generated_at=data.generated_at,
        window=ReportWindow(since=data.since, until=data.until),
        summary=ReportSummary(
            completed_count=len(data.completed),
            delayed_count=len(data.delayed),
            blocker_count=len(data.blockers),
            total_estimated_hours=float(round_half_up(data.total_estimated_hours, 2)),
            total_logged_hours=float(round_half_up(data.total_logged_hours, 2)),
        ),
        completed=[
            CompletedTaskRow(
                task_id=row.task_id,
                title=row.title,
                milestone=row.milestone,
                assignees=row.assignees,
                completed_at=row.completed_at,
                logged_hours=float(row.logged_hours),
            )
            for row in data.completed
        ],
        delayed=[
            DelayedTaskRow(
                task_id=row.task_id,
                title=row.title,
                milestone=row.milestone,
                assignees=row.assignees,
                due_date=row.due_date,
                days_overdue=days,
                status=row.status,
                priority=row.priority,
            )
            for row, days in data.delayed
        ],
        blockers=[
            BlockerRow(
                comment_id=blocker.comment_id,
                task_id=blocker.task.task_id,
                task_title=blocker.task.title,
                author=blocker.author,
                body=blocker.body,
                created_at=blocker.created_at,
            )
            for blocker in data.blockers
        ],
    )


def _csv_datetime(value: datetime | None) -> str:
    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ") if value is not None else ""


def _csv_hours(value: Decimal | None) -> str:
    return f"{round_half_up(to_decimal(value), 2):.2f}"


def _csv_estimate(value: Decimal | None) -> str:
    return "" if value is None else f"{round_half_up(to_decimal(value), 2):.2f}"


def _csv_row(section: str, task: TaskRow, detail: str) -> list[str]:
    return [
        section,
        str(task.task_id),
        task.title,
        task.status,
        task.priority,
        ";".join(task.assignees),
        _csv_datetime(task.due_date),
        _csv_datetime(task.completed_at) if section == "completed" else "",
        _csv_estimate(task.estimate_hours),
        _csv_hours(task.logged_hours),
        task.milestone or "",
        detail,
    ]


def to_csv(data: ReportData) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(CSV_HEADER)
    for row in data.completed:
        writer.writerow(_csv_row("completed", row, ""))
    for row, days_overdue in data.delayed:
        writer.writerow(_csv_row("delayed", row, str(days_overdue)))
    for blocker in data.blockers:
        writer.writerow(_csv_row("blocker", blocker.task, blocker.body))
    return "\ufeff" + buffer.getvalue()


def csv_filename(data: ReportData) -> str:
    return f"taskaty-status-{project_slug(data.project_name)}-{data.generated_at.date().isoformat()}.csv"
