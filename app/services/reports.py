from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Comment, Milestone, Project, Task, TaskAssignee, TaskStatus, TimeEntry, User
from ..models.base import as_utc, iso_utc, utcnow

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


def project_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60].strip("-")
    return slug or "project"


def _format_hours(value: Decimal | None) -> str:
    if value is None:
        return ""
    return f"{Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def _assignee_names(session: Session, task_ids: list) -> dict:
    grouped: dict = defaultdict(list)
    if not task_ids:
        return grouped
    rows = session.execute(
        select(TaskAssignee.task_id, User.display_name)
        .join(User, User.id == TaskAssignee.user_id)
        .where(TaskAssignee.task_id.in_(task_ids))
        .order_by(User.display_name.asc(), User.id.asc())
    ).all()
    for task_id, display_name in rows:
        grouped[task_id].append(display_name)
    return grouped


def build_status_report(
    session: Session,
    project: Project,
    *,
    since: datetime,
    until: datetime,
    now: datetime | None = None,
) -> dict:
    now = as_utc(now) or utcnow()
    since = as_utc(since)
    until = as_utc(until)

    tasks = list(session.scalars(select(Task).where(Task.project_id == project.id)).all())
    task_ids = [task.id for task in tasks]
    assignees = _assignee_names(session, task_ids)
    logged_by_task = {
        task_id: Decimal(total or 0)
        for task_id, total in session.execute(
            select(TimeEntry.task_id, func.sum(TimeEntry.hours))
            .join(Task, Task.id == TimeEntry.task_id)
            .where(Task.project_id == project.id)
            .group_by(TimeEntry.task_id)
        ).all()
    }
    milestone_titles = {
        milestone_id: title
        for milestone_id, title in session.execute(
            select(Milestone.id, Milestone.title).where(Milestone.project_id == project.id)
        ).all()
    }

    completed_rows: list[dict] = []
    delayed_rows: list[dict] = []
    for task in tasks:
        completed_at = as_utc(task.completed_at)
        due_date = as_utc(task.due_date)
        milestone_title = milestone_titles.get(task.milestone_id) if task.milestone_id else None
        names = assignees.get(task.id, [])
        logged = logged_by_task.get(task.id, Decimal("0"))

        if task.status == TaskStatus.COMPLETED and completed_at is not None:
            if since <= completed_at <= until:
                completed_rows.append(
                    {
                        "task_id": str(task.id),
                        "title": task.title,
                        "milestone": milestone_title,
                        "assignees": names,
                        "completed_at": iso_utc(completed_at),
                        "logged_hours": float(round(Decimal(logged), 2)),
                        "_sort": completed_at,
                    }
                )
        elif task.status != TaskStatus.COMPLETED and due_date is not None and due_date < now:
            delayed_rows.append(
                {
                    "task_id": str(task.id),
                    "title": task.title,
                    "milestone": milestone_title,
                    "assignees": names,
                    "due_date": iso_utc(due_date),
                    "days_overdue": max(0, (now.date() - due_date.date()).days),
                    "status": task.status,
                    "priority": task.priority,
                    "_sort": due_date,
                }
            )

    completed_rows.sort(key=lambda row: row["_sort"])
    delayed_rows.sort(key=lambda row: row["_sort"])

    blocker_rows: list[dict] = []
    if task_ids:
        comment_rows = session.execute(
            select(Comment, Task)
            .join(Task, Task.id == Comment.task_id)
            .where(
                Comment.task_id.in_(task_ids),
                Comment.is_blocker.is_(True),
                Task.status != TaskStatus.COMPLETED,
            )
            .order_by(Comment.created_at.desc(), Comment.id.desc())
        ).all()
        for comment, task in comment_rows:
            created_at = as_utc(comment.created_at)
            if not (since <= created_at <= until):
                continue
            author = session.get(User, comment.author_id)
            blocker_rows.append(
                {
                    "comment_id": str(comment.id),
                    "task_id": str(task.id),
                    "task_title": task.title,
                    "author": author.display_name if author is not None else "Unknown",
                    "body": comment.body,
                    "created_at": iso_utc(created_at),
                }
            )

    total_estimated = sum(
        (Decimal(task.estimate_hours) for task in tasks if task.estimate_hours is not None),
        Decimal("0"),
    )
    total_logged = sum(logged_by_task.values(), Decimal("0"))

    for row in completed_rows:
        row.pop("_sort", None)
    for row in delayed_rows:
        row.pop("_sort", None)

    return {
        "project_id": str(project.id),
        "project_name": project.name,
        "generated_at": iso_utc(now),
        "window": {"since": iso_utc(since), "until": iso_utc(until)},
        "summary": {
            "completed_count": len(completed_rows),
            "delayed_count": len(delayed_rows),
            "blocker_count": len(blocker_rows),
            "total_estimated_hours": float(round(total_estimated, 2)),
            "total_logged_hours": float(round(total_logged, 2)),
        },
        "completed": completed_rows,
        "delayed": delayed_rows,
        "blockers": blocker_rows,
    }


def render_status_report_csv(report: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)

    for row in report["completed"]:
        writer.writerow(
            [
                "completed",
                row["task_id"],
                row["title"],
                "completed",
                "",
                ";".join(row["assignees"]),
                "",
                row["completed_at"],
                "",
                _format_hours(Decimal(str(row["logged_hours"]))),
                row["milestone"] or "",
                "",
            ]
        )

    for row in report["delayed"]:
        writer.writerow(
            [
                "delayed",
                row["task_id"],
                row["title"],
                row["status"].value if hasattr(row["status"], "value") else row["status"],
                row["priority"].value if hasattr(row["priority"], "value") else row["priority"],
                ";".join(row["assignees"]),
                row["due_date"],
                "",
                "",
                "",
                row["milestone"] or "",
                str(row["days_overdue"]),
            ]
        )

    for row in report["blockers"]:
        writer.writerow(
            [
                "blocker",
                row["task_id"],
                row["task_title"],
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                row["body"],
            ]
        )

    return ("\ufeff" + buffer.getvalue()).encode("utf-8")
