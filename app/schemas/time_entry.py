from __future__ import annotations

from datetime import date

from app.models.enums import TimeEntrySource

from .common import ApiModel, Page, ResponseModel
from .task import AssigneeOut


class TimeEntryCreateRequest(ApiModel):
    hours: float
    entry_date: date | None = None
    note: str | None = None


class TimeEntryOut(ResponseModel):
    id: str
    task_id: str
    user: AssigneeOut
    entry_date: str
    hours: float
    note: str | None
    source: TimeEntrySource
    created_at: str


class TimeEntryPage(Page[TimeEntryOut]):
    total_hours: float


class TimerOut(ResponseModel):
    id: str
    task_id: str
    user_id: str
    started_at: str
    stopped_at: str | None
    elapsed_seconds: int
    stopped_previous: bool


class TimerStopOut(ResponseModel):
    timer: TimerOut
    time_entry: TimeEntryOut


class ActiveTimerOut(ResponseModel):
    timer: TimerOut | None
