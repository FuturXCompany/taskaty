"""Manual time entries, the start/stop timer and task totals."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..errors import ApiError
from ..models import Task, TimeEntry, TimeEntrySource, Timer, User
from ..schemas.time_entry import TimeEntryCreate, TimeEntryOut, TimerOut
from ..schemas.user import UserBrief
from .numbers import round_half_up, to_decimal


def create_time_entry(session: Session, task: Task, user: User, payload: TimeEntryCreate) -> TimeEntry:
    now = utcnow()
    entry = TimeEntry(
        task_id=task.id,
        user_id=user.id,
        entry_date=payload.entry_date or now.date(),
        hours=round_half_up(to_decimal(payload.hours), 2),
        note=payload.note,
        source=TimeEntrySource.MANUAL.value,
        created_at=now,
    )
    session.add(entry)
    session.commit()
    return entry


def list_time_entries(
    session: Session, task_id: uuid.UUID, limit: int, offset: int
) -> tuple[list[TimeEntry], int, Decimal]:
    base = select(TimeEntry).where(TimeEntry.task_id == task_id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(TimeEntry.created_at.asc(), TimeEntry.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    total_hours = session.scalar(
        select(func.coalesce(func.sum(TimeEntry.hours), 0)).where(TimeEntry.task_id == task_id)
    )
    return items, total, round_half_up(to_decimal(total_hours), 2)


def serialize_time_entry(session: Session, entry: TimeEntry) -> TimeEntryOut:
    user = session.get(User, entry.user_id)
    return TimeEntryOut(
        id=entry.id,
        task_id=entry.task_id,
        user=UserBrief(id=user.id, display_name=user.display_name),
        entry_date=entry.entry_date,
        hours=float(entry.hours),
        note=entry.note,
        source=entry.source,
        created_at=as_utc(entry.created_at),
    )


def running_timer_for_user(session: Session, user_id: uuid.UUID) -> Timer | None:
    return session.scalar(select(Timer).where(Timer.user_id == user_id, Timer.stopped_at.is_(None)))


def _elapsed_seconds(timer: Timer, now: datetime) -> int:
    started = as_utc(timer.started_at)
    end = as_utc(timer.stopped_at) if timer.stopped_at is not None else now
    return max(0, int((end - started).total_seconds()))


def serialize_timer(timer: Timer, now: datetime, stopped_previous: bool = False) -> TimerOut:
    return TimerOut(
        id=timer.id,
        task_id=timer.task_id,
        user_id=timer.user_id,
        started_at=as_utc(timer.started_at),
        stopped_at=as_utc(timer.stopped_at),
        elapsed_seconds=_elapsed_seconds(timer, now),
        stopped_previous=stopped_previous,
    )


def _stop_timer(session: Session, timer: Timer, now: datetime) -> TimeEntry:
    timer.stopped_at = now
    elapsed = _elapsed_seconds(timer, now)
    hours = round_half_up(Decimal(elapsed) / Decimal(3600), 2)
    if hours < Decimal("0.01"):
        hours = Decimal("0.01")
    if hours > Decimal("24.00"):
        hours = Decimal("24.00")
    entry = TimeEntry(
        task_id=timer.task_id,
        user_id=timer.user_id,
        entry_date=as_utc(timer.started_at).date(),
        hours=hours,
        note=None,
        source=TimeEntrySource.TIMER.value,
        created_at=now,
    )
    session.add(entry)
    return entry


def start_timer(session: Session, task: Task, user: User, now: datetime | None = None) -> tuple[Timer, bool]:
    now = now or utcnow()
    stopped_previous = False
    running = running_timer_for_user(session, user.id)
    if running is not None:
        _stop_timer(session, running, now)
        session.flush()
        stopped_previous = True
    timer = Timer(task_id=task.id, user_id=user.id, started_at=now)
    session.add(timer)
    session.commit()
    return timer, stopped_previous


def stop_timer(session: Session, task: Task, user: User, now: datetime | None = None) -> tuple[Timer, TimeEntry]:
    now = now or utcnow()
    running = session.scalar(
        select(Timer).where(Timer.user_id == user.id, Timer.task_id == task.id, Timer.stopped_at.is_(None))
    )
    if running is None:
        raise ApiError(409, "conflict", "No running timer for this task")
    entry = _stop_timer(session, running, now)
    session.commit()
    return running, entry


def stop_running_timers_for_tasks(session: Session, user_id: uuid.UUID, task_ids: list[uuid.UUID], now: datetime) -> None:
    """Stop any running timer the user has on one of ``task_ids`` and record its entry."""
    if not task_ids:
        return
    running = session.scalar(
        select(Timer).where(
            Timer.user_id == user_id,
            Timer.task_id.in_(task_ids),
            Timer.stopped_at.is_(None),
        )
    )
    if running is not None:
        _stop_timer(session, running, now)
