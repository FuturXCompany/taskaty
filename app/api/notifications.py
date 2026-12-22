"""Notification endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import as_utc, get_db
from ..models import Notification, User
from ..schemas.notification import NotificationOut, NotificationPage, ReadAllResponse
from ..security import get_current_user
from ..services import notifications as notification_service

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def serialize_notification(notification: Notification) -> NotificationOut:
    return NotificationOut(
        id=notification.id,
        type=notification.type,
        title=notification.title,
        body=notification.body,
        task_id=notification.task_id,
        project_id=notification.project_id,
        created_at=as_utc(notification.created_at),
        read_at=as_utc(notification.read_at),
    )


@router.get("", response_model=NotificationPage)
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> NotificationPage:
    items, total, unread_count = notification_service.list_notifications(session, user.id, unread_only, limit, offset)
    return NotificationPage(
        items=[serialize_notification(item) for item in items],
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


@router.post("/read-all", response_model=ReadAllResponse)
def read_all_notifications(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ReadAllResponse:
    updated = notification_service.mark_all_read(session, user.id)
    return ReadAllResponse(updated=updated)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> NotificationOut:
    notification = notification_service.mark_read(session, user.id, notification_id)
    return serialize_notification(notification)
