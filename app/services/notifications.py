from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import Notification, NotificationType, User
from ..models.base import iso_utc, utcnow


def serialize_notification(notification: Notification) -> dict:
    return {
        "id": str(notification.id),
        "type": notification.type,
        "title": notification.title,
        "body": notification.body,
        "task_id": str(notification.task_id) if notification.task_id else None,
        "project_id": str(notification.project_id) if notification.project_id else None,
        "created_at": iso_utc(notification.created_at),
        "read_at": iso_utc(notification.read_at),
    }


def create_notification(
    session: Session,
    *,
    user_id: uuid.UUID,
    type: NotificationType,
    title: str,
    body: str | None = None,
    task_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        task_id=task_id,
        project_id=project_id,
        dedupe_key=dedupe_key,
        created_at=utcnow(),
    )
    session.add(notification)
    return notification


def notify_users(
    session: Session,
    user_ids: Iterable[uuid.UUID | None],
    *,
    type: NotificationType,
    title: str,
    body: str | None = None,
    task_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    exclude: uuid.UUID | None = None,
) -> list[Notification]:
    """One notification per distinct recipient, never for the excluded actor."""
    created: list[Notification] = []
    seen: set[uuid.UUID] = set()
    for user_id in user_ids:
        if user_id is None or user_id in seen:
            continue
        if exclude is not None and user_id == exclude:
            continue
        seen.add(user_id)
        created.append(
            create_notification(
                session,
                user_id=user_id,
                type=type,
                title=title,
                body=body,
                task_id=task_id,
                project_id=project_id,
            )
        )
    return created


def insert_deduplicated(session: Session, values: dict) -> bool:
    """INSERT ... ON CONFLICT (dedupe_key) DO NOTHING. True when a row was inserted."""
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    statement = (
        dialect_insert(Notification)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    result = session.execute(statement)
    return (result.rowcount or 0) > 0


def list_notifications(
    session: Session,
    user: User,
    *,
    unread_only: bool,
    limit: int,
    offset: int,
) -> tuple[list[Notification], int, int]:
    base = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    unread_count = (
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
        or 0
    )
    return items, total, unread_count


def mark_read(session: Session, user: User, notification_id: uuid.UUID) -> Notification:
    notification = session.get(Notification, notification_id)
    if notification is None or notification.user_id != user.id:
        raise ApiError(404, "not_found", "Notification not found")
    if notification.read_at is None:
        notification.read_at = utcnow()
        session.commit()
    return notification


def mark_all_read(session: Session, user: User) -> int:
    unread = list(
        session.scalars(
            select(Notification).where(
                Notification.user_id == user.id, Notification.read_at.is_(None)
            )
        ).all()
    )
    now = utcnow()
    for notification in unread:
        notification.read_at = now
    session.commit()
    return len(unread)
