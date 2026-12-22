from __future__ import annotations

from app.models.enums import NotificationType

from .common import Page, ResponseModel


class NotificationOut(ResponseModel):
    id: str
    type: NotificationType
    title: str
    body: str | None
    task_id: str | None
    project_id: str | None
    created_at: str
    read_at: str | None


class NotificationPage(Page[NotificationOut]):
    unread_count: int


class ReadAllOut(ResponseModel):
    updated: int
