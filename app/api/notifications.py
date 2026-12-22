from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas.notification import NotificationOut, NotificationPage, ReadAllOut
from ..security import get_current_user
from ..services import notifications as notification_service
from ..services.rbac import parse_uuid

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=NotificationPage)
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    items, total, unread_count = notification_service.list_notifications(
        session, user, unread_only=unread_only, limit=limit, offset=offset
    )
    return {
        "items": [notification_service.serialize_notification(item) for item in items],
        "total": total,
        "unread_count": unread_count,
        "limit": limit,
        "offset": offset,
    }


@router.post("/read-all", response_model=ReadAllOut)
def mark_all_read(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    return {"updated": notification_service.mark_all_read(session, user)}


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    notification = notification_service.mark_read(
        session, user, parse_uuid(notification_id, "Notification")
    )
    return notification_service.serialize_notification(notification)
