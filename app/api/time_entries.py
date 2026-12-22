from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import TimeEntry, User
from ..schemas.time_entry import (
    ActiveTimerOut,
    TimeEntryCreateRequest,
    TimeEntryOut,
    TimeEntryPage,
    TimerOut,
    TimerStopOut,
)
from ..security import get_current_user
from ..services import time_tracking as time_service
from ..services.rbac import parse_uuid, resolve_task

router = APIRouter(prefix="/api", tags=["time"])


@router.post("/tasks/{task_id}/time-entries", status_code=201, response_model=TimeEntryOut)
def create_time_entry(
    task_id: str,
    payload: TimeEntryCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    entry = time_service.create_time_entry(
        session,
        task,
        user,
        hours=payload.hours,
        entry_date=payload.entry_date,
        note=payload.note,
    )
    return time_service.serialize_time_entry(session, entry)


@router.get("/tasks/{task_id}/time-entries", response_model=TimeEntryPage)
def list_time_entries(
    task_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    items, total, total_hours = time_service.list_time_entries(
        session, task, limit=limit, offset=offset
    )
    return {
        "items": [time_service.serialize_time_entry(session, item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
        "total_hours": float(total_hours),
    }


@router.delete("/time-entries/{entry_id}", status_code=204)
def delete_time_entry(
    entry_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    entry = session.get(TimeEntry, parse_uuid(entry_id, "Time entry"))
    if entry is None:
        raise ApiError(404, "not_found", "Time entry not found")
    _task, _project, _workspace, role = resolve_task(session, entry.task_id, user)
    time_service.delete_time_entry(session, entry.id, user, role)
    return Response(status_code=204)


@router.post("/tasks/{task_id}/timer/start", status_code=201, response_model=TimerOut)
def start_timer(
    task_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    timer, stopped_previous = time_service.start_timer(session, task, user)
    return time_service.serialize_timer(timer, stopped_previous=stopped_previous)


@router.post("/tasks/{task_id}/timer/stop", response_model=TimerStopOut)
def stop_timer(
    task_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    timer, entry = time_service.stop_timer(session, task, user)
    return {
        "timer": time_service.serialize_timer(timer, stopped_previous=False),
        "time_entry": time_service.serialize_time_entry(session, entry),
    }


@router.get("/timers/active", response_model=ActiveTimerOut)
def get_active_timer(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    timer = time_service.active_timer(session, user)
    return {
        "timer": time_service.serialize_timer(timer, stopped_previous=False)
        if timer is not None
        else None
    }
