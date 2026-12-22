"""The deadline-alert sweep and its command-line entry point."""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import as_utc, make_engine, make_sessionmaker, utcnow
from ..models import (
    NotificationType,
    Project,
    Task,
    TaskAssignee,
    TaskStatus,
    WorkspaceMember,
    WorkspaceRole,
)
from ..services.notifications import insert_notification_ignore


class AlertRunResult(BaseModel):
    reminders_created: int
    overdue_flagged: int
    overdue_notifications_created: int
    skipped_duplicates: int
    ran_at: datetime


def _parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    return as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def run_deadline_alerts(
    session: Session,
    now: datetime | None = None,
    reminder_window_hours: int | None = None,
    commit: bool = True,
) -> AlertRunResult:
    """Run the reminder and overdue sweeps once.

    Every notification carries a recipient-scoped ``dedupe_key``, so running the
    sweep twice on the same day creates no duplicates.
    """
    now = as_utc(now) or utcnow()
    if reminder_window_hours is None:
        reminder_window_hours = Settings().reminder_window_hours
    run_date = now.date().isoformat()
    horizon = now + timedelta(hours=reminder_window_hours)

    reminders_created = 0
    overdue_flagged = 0
    overdue_notifications_created = 0
    skipped_duplicates = 0

    reminder_tasks = session.scalars(
        select(Task).where(
            Task.status != TaskStatus.COMPLETED.value,
            Task.due_date.is_not(None),
            Task.due_date >= now,
            Task.due_date <= horizon,
        )
    ).all()
    for task in reminder_tasks:
        assignee_ids = session.scalars(select(TaskAssignee.user_id).where(TaskAssignee.task_id == task.id)).all()
        for user_id in assignee_ids:
            values = {
                "id": uuid.uuid4(),
                "user_id": user_id,
                "type": NotificationType.DEADLINE_REMINDER.value,
                "title": f"Deadline approaching: {task.title}",
                "body": f"Due {as_utc(task.due_date).strftime('%Y-%m-%d %H:%M UTC')}",
                "task_id": task.id,
                "project_id": task.project_id,
                "dedupe_key": f"deadline_reminder:{task.id}:{user_id}:{run_date}",
                "created_at": now,
                "read_at": None,
            }
            if insert_notification_ignore(session, values):
                reminders_created += 1
            else:
                skipped_duplicates += 1

    overdue_tasks = session.scalars(
        select(Task).where(
            Task.status != TaskStatus.COMPLETED.value,
            Task.due_date.is_not(None),
            Task.due_date < now,
        )
    ).all()
    for task in overdue_tasks:
        if not task.is_overdue:
            task.is_overdue = True
            overdue_flagged += 1
        project = session.get(Project, task.project_id)
        manager_ids = session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == project.workspace_id,
                WorkspaceMember.role.in_([WorkspaceRole.OWNER.value, WorkspaceRole.MANAGER.value]),
            )
        ).all()
        for user_id in manager_ids:
            values = {
                "id": uuid.uuid4(),
                "user_id": user_id,
                "type": NotificationType.OVERDUE.value,
                "title": f"Task overdue: {task.title}",
                "body": f"Was due {as_utc(task.due_date).strftime('%Y-%m-%d %H:%M UTC')}",
                "task_id": task.id,
                "project_id": task.project_id,
                "dedupe_key": f"overdue:{task.id}:{user_id}:{run_date}",
                "created_at": now,
                "read_at": None,
            }
            if insert_notification_ignore(session, values):
                overdue_notifications_created += 1
            else:
                skipped_duplicates += 1

    if commit:
        session.commit()
    else:
        session.rollback()

    return AlertRunResult(
        reminders_created=reminders_created,
        overdue_flagged=overdue_flagged,
        overdue_notifications_created=overdue_notifications_created,
        skipped_duplicates=skipped_duplicates,
        ran_at=now,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Taskaty deadline-alert sweep once.")
    parser.add_argument("--now", help="ISO-8601 UTC timestamp to evaluate the sweep at")
    parser.add_argument("--dry-run", action="store_true", help="Report what would happen without writing")
    args = parser.parse_args(argv)

    settings = Settings()
    engine = make_engine(settings.database_url)
    session = make_sessionmaker(engine)()
    try:
        result = run_deadline_alerts(
            session,
            now=_parse_now(args.now),
            reminder_window_hours=settings.reminder_window_hours,
            commit=not args.dry_run,
        )
    finally:
        session.close()
    print(json.dumps(result.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
