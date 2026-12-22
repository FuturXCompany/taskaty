from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import Task, TimeEntry, TimeEntrySource, Timer, User
from ..models.base import as_utc, iso_utc, utcnow

MAX_ENTRY_HOURS = Decimal("24")
MIN_ENTRY_HOURS = Decimal("0.01")


def _hours_error(message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": "hours", "message": message}],
    )


def round_half_up(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def serialize_time_entry(session: Session, entry: TimeEntry) -> dict:
    user = session.get(User, entry.user_id)
    return {
        "id": str(entry.id),
        "task_id": str(entry.task_id),
        "user": {
            "id": str(entry.user_id),
            "display_name": user.display_name if user is not None else "Unknown",
        },
        "entry_date": entry.entry_date.isoformat(),
        "hours": float(entry.hours),
        "note": entry.note,
        "source": entry.source,
        "created_at": iso_utc(entry.created_at),
    }


def serialize_timer(
    timer: Timer, *, stopped_previous: bool = False, now: datetime | None = None
) -> dict:
    started = as_utc(timer.started_at)
    stopped = as_utc(timer.stopped_at)
    end = stopped or (now or utcnow())
    elapsed = max(0, int((end - started).total_seconds())) if started is not None else 0
    return {
        "id": str(timer.id),
        "task_id": str(timer.task_id),
        "user_id": str(timer.user_id),
        "started_at": iso_utc(timer.started_at),
        "stopped_at": iso_utc(timer.stopped_at),
        "elapsed_seconds": elapsed,
        "stopped_previous": stopped_previous,
    }


def create_time_entry(
    session: Session,
    task: Task,
    actor: User,
    *,
    hours: float,
    entry_date: date | None = None,
    note: str | None = None,
) -> TimeEntry:
    value = Decimal(str(hours))
    if value <= 0:
        raise _hours_error("must be greater than 0")
    if value > MAX_ENTRY_HOURS:
        raise _hours_error("must be at most 24")
    rounded = round_half_up(value, 2)
    if rounded <= 0:
        raise _hours_error("must be greater than 0")
    if note is not None and len(note) > 500:
        raise ApiError(
            400,
            "validation_error",
            "Request validation failed",
            [{"field": "note", "message": "must be at most 500 characters"}],
        )

    now = utcnow()
    entry = TimeEntry(
        task_id=task.id,
        user_id=actor.id,
        entry_date=entry_date or now.date(),
        hours=rounded,
        note=note,
        source=TimeEntrySource.MANUAL,
        created_at=now,
    )
    session.add(entry)
    session.commit()
    return entry


def list_time_entries(
    session: Session, task: Task, *, limit: int, offset: int
) -> tuple[list[TimeEntry], int, Decimal]:
    base = select(TimeEntry).where(TimeEntry.task_id == task.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(TimeEntry.entry_date.desc(), TimeEntry.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    total_hours = (
        session.scalar(
            select(func.coalesce(func.sum(TimeEntry.hours), 0)).where(TimeEntry.task_id == task.id)
        )
        or Decimal("0")
    )
    return items, total, Decimal(total_hours)


def _stop_timer_row(session: Session, timer: Timer, now: datetime) -> TimeEntry:
    started = as_utc(timer.started_at) or now
    timer.stopped_at = now
    elapsed = max(0, int((now - started).total_seconds()))
    hours = round_half_up(Decimal(elapsed) / Decimal(3600), 2)
    if hours < MIN_ENTRY_HOURS:
        hours = MIN_ENTRY_HOURS
    entry = TimeEntry(
        task_id=timer.task_id,
        user_id=timer.user_id,
        entry_date=started.date(),
        hours=hours,
        note=None,
        source=TimeEntrySource.TIMER,
        created_at=now,
    )
    session.add(entry)
    return entry


def start_timer(session: Session, task: Task, actor: User) -> tuple[Timer, bool]:
    now = utcnow()
    running = session.scalar(
        select(Timer).where(Timer.user_id == actor.id, Timer.stopped_at.is_(None))
    )
    stopped_previous = False
    if running is not None:
        _stop_timer_row(session, running, now)
        stopped_previous = True
    timer = Timer(task_id=task.id, user_id=actor.id, started_at=now, stopped_at=None)
    session.add(timer)
    session.commit()
    return timer, stopped_previous


def stop_timer(session: Session, task: Task, actor: User) -> tuple[Timer, TimeEntry]:
    running = session.scalar(
        select(Timer).where(
            Timer.user_id == actor.id,
            Timer.task_id == task.id,
            Timer.stopped_at.is_(None),
        )
    )
    if running is None:
        raise ApiError(409, "conflict", "No running timer for this task")
    entry = _stop_timer_row(session, running, utcnow())
    session.commit()
    return running, entry


def active_timer(session: Session, actor: User) -> Timer | None:
    return session.scalar(
        select(Timer).where(Timer.user_id == actor.id, Timer.stopped_at.is_(None))
    )


def delete_time_entry(session: Session, entry_id: uuid.UUID, actor: User, role) -> None:
    entry = session.get(TimeEntry, entry_id)
    if entry is None:
        raise ApiError(404, "not_found", "Time entry not found")
    if entry.user_id != actor.id and role.value not in {"owner", "manager"}:
        raise ApiError(403, "forbidden", "You cannot delete another member's time entry")
    session.delete(entry)
    session.commit()
