from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import create_engine_from_settings, create_session_factory
from ..models import (
    NotificationType,
    Project,
    Task,
    TaskAssignee,
    TaskStatus,
    WorkspaceMember,
    WorkspaceRole,
)
from ..models.base import as_utc, iso_utc, utcnow
from ..services.notifications import insert_deduplicated


@dataclass
class AlertRunResult:
    reminders_created: int
    overdue_flagged: int
    overdue_notifications_created: int
    skipped_duplicates: int
    ran_at: datetime

    def as_dict(self) -> dict:
        return {
            "reminders_created": self.reminders_created,
            "overdue_flagged": self.overdue_flagged,
            "overdue_notifications_created": self.overdue_notifications_created,
            "skipped_duplicates": self.skipped_duplicates,
            "ran_at": iso_utc(self.ran_at),
        }


def _manager_ids(session: Session, workspace_id) -> list:
    return list(
        session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role.in_([WorkspaceRole.OWNER, WorkspaceRole.MANAGER]),
            )
        ).all()
    )


def run_deadline_alerts(
    session: Session,
    now: datetime | None = None,
    settings=None,
    *,
    commit: bool = True,
) -> AlertRunResult:
    """One reminder sweep and one overdue sweep over every task (docs/architecture.md 8)."""
    settings = settings or get_settings()
    now = as_utc(now) or utcnow()
    run_date = now.date().isoformat()
    window_end = now + timedelta(hours=settings.reminder_window_hours)

    reminders_created = 0
    overdue_flagged = 0
    overdue_notifications_created = 0
    skipped_duplicates = 0

    tasks = list(
        session.scalars(
            select(Task).where(Task.status != TaskStatus.COMPLETED, Task.due_date.is_not(None))
        ).all()
    )

    for task in tasks:
        due_date = as_utc(task.due_date)
        if due_date is None:
            continue

        if now <= due_date <= window_end:
            assignee_ids = list(
                session.scalars(
                    select(TaskAssignee.user_id).where(TaskAssignee.task_id == task.id)
                ).all()
            )
            for user_id in assignee_ids:
                inserted = insert_deduplicated(
                    session,
                    {
                        "id": _new_id(),
                        "user_id": user_id,
                        "type": NotificationType.DEADLINE_REMINDER,
                        "title": f"Due soon: {task.title}",
                        "body": f"This task is due {iso_utc(due_date)}",
                        "task_id": task.id,
                        "project_id": task.project_id,
                        "dedupe_key": f"deadline_reminder:{task.id}:{user_id}:{run_date}",
                        "created_at": now,
                        "read_at": None,
                    },
                )
                if inserted:
                    reminders_created += 1
                else:
                    skipped_duplicates += 1

        if due_date < now:
            if not task.is_overdue:
                task.is_overdue = True
                overdue_flagged += 1
            project = session.get(Project, task.project_id)
            if project is None:
                continue
            for user_id in _manager_ids(session, project.workspace_id):
                inserted = insert_deduplicated(
                    session,
                    {
                        "id": _new_id(),
                        "user_id": user_id,
                        "type": NotificationType.OVERDUE,
                        "title": f"Overdue: {task.title}",
                        "body": f"This task was due {iso_utc(due_date)}",
                        "task_id": task.id,
                        "project_id": task.project_id,
                        "dedupe_key": f"overdue:{task.id}:{user_id}:{run_date}",
                        "created_at": now,
                        "read_at": None,
                    },
                )
                if inserted:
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


def _new_id():
    import uuid

    return uuid.uuid4()


def _parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Taskaty deadline-alert sweep")
    parser.add_argument("--now", help="ISO-8601 timestamp to run the sweep at")
    parser.add_argument("--dry-run", action="store_true", help="Report without writing")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_engine_from_settings(settings)
    session = create_session_factory(engine)()
    try:
        result = run_deadline_alerts(
            session,
            now=_parse_now(args.now),
            settings=settings,
            commit=not args.dry_run,
        )
        print(json.dumps(result.as_dict()))
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
