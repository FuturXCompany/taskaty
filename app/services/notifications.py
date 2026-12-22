"""Notification creation, listing and read marking."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import utcnow
from ..errors import ApiError
from ..models import Notification


def create_notification(
    session: Session,
    *,
    user_id: uuid.UUID,
    type: str,
    title: str,
    body: str | None = None,
    task_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
    created_at: datetime | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        task_id=task_id,
        project_id=project_id,
        dedupe_key=dedupe_key,
        created_at=created_at or utcnow(),
    )
    session.add(notification)
    return notification


def insert_notification_ignore(session: Session, values: dict) -> bool:
    """Insert a notification, skipping it when its ``dedupe_key`` already exists.

    Returns ``True`` when a row was actually inserted. The conflict handling is
    done by the database (``ON CONFLICT (dedupe_key) DO NOTHING`` on PostgreSQL,
    ``INSERT OR IGNORE`` on SQLite), so the rule holds across processes.
    """
    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert

        stmt = dialect_insert(Notification).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"])
    elif dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert

        stmt = dialect_insert(Notification).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"])
    else:  # pragma: no cover - only SQLite and PostgreSQL are supported
        existing = session.scalar(select(Notification.id).where(Notification.dedupe_key == values.get("dedupe_key")))
        if existing is not None:
            return False
        session.add(Notification(**values))
        return True
    result = session.execute(stmt)
    return (result.rowcount or 0) > 0


def list_notifications(
    session: Session,
    user_id: uuid.UUID,
    unread_only: bool,
    limit: int,
    offset: int,
) -> tuple[list[Notification], int, int]:
    base = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    unread_count = (
        session.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    return items, total, unread_count


def mark_read(session: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification:
    notification = session.get(Notification, notification_id)
    if notification is None or notification.user_id != user_id:
        raise ApiError(404, "not_found", "Notification not found")
    if notification.read_at is None:
        notification.read_at = utcnow()
        session.commit()
    return notification


def mark_all_read(session: Session, user_id: uuid.UUID) -> int:
    result = session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    session.commit()
    return int(result.rowcount or 0)
