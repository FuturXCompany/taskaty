"""Time entry and timer schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import Field

from .common import Page, StrictModel
from .user import UserBrief


class TimeEntryCreate(StrictModel):
    hours: float = Field(gt=0, le=24)
    entry_date: date | None = None
    note: str | None = Field(default=None, max_length=500)


class TimeEntryOut(StrictModel):
    id: uuid.UUID
    task_id: uuid.UUID
    user: UserBrief
    entry_date: date
    hours: float
    note: str | None
    source: str
    created_at: datetime


class TimeEntryPage(Page[TimeEntryOut]):
    total_hours: float


class TimerOut(StrictModel):
    id: uuid.UUID
    task_id: uuid.UUID
    user_id: uuid.UUID
    started_at: datetime
    stopped_at: datetime | None
    elapsed_seconds: int
    stopped_previous: bool = False


class TimerStopResponse(StrictModel):
    timer: TimerOut
    time_entry: TimeEntryOut


class ActiveTimerResponse(StrictModel):
    timer: TimerOut | None
