"""Notification schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from .common import Page, StrictModel


class NotificationOut(StrictModel):
    id: uuid.UUID
    type: str
    title: str
    body: str | None
    task_id: uuid.UUID | None
    project_id: uuid.UUID | None
    created_at: datetime
    read_at: datetime | None


class NotificationPage(Page[NotificationOut]):
    unread_count: int


class ReadAllResponse(StrictModel):
    updated: int
