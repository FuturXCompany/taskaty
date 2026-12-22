"""Time entry and timer endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..errors import ApiError
from ..models import Project, Task, TimeEntry, User
from ..schemas.time_entry import (
    ActiveTimerResponse,
    TimeEntryCreate,
    TimeEntryOut,
    TimeEntryPage,
    TimerOut,
    TimerStopResponse,
)
from ..security import get_current_user
from ..services import time_tracking as time_service
from ..services.rbac import effective_role, require_task_role

router = APIRouter(tags=["time"])


@router.post("/api/tasks/{task_id}/time-entries", status_code=201, response_model=TimeEntryOut)
def create_time_entry(
    task_id: uuid.UUID,
    payload: TimeEntryCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TimeEntryOut:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    entry = time_service.create_time_entry(session, task, user, payload)
    return time_service.serialize_time_entry(session, entry)


@router.get("/api/tasks/{task_id}/time-entries", response_model=TimeEntryPage)
def list_time_entries(
    task_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TimeEntryPage:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    items, total, total_hours = time_service.list_time_entries(session, task.id, limit, offset)
    return TimeEntryPage(
        items=[time_service.serialize_time_entry(session, entry) for entry in items],
        total=total,
        limit=limit,
        offset=offset,
        total_hours=float(total_hours),
    )


@router.delete("/api/time-entries/{entry_id}", status_code=204, response_class=Response)
def delete_time_entry(
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    entry = session.get(TimeEntry, entry_id)
    if entry is None:
        raise ApiError(404, "not_found", "Time entry not found")
    task = session.get(Task, entry.task_id)
    project = session.get(Project, task.project_id)
    role = effective_role(session, user, project.workspace_id)
    if role is None:
        raise ApiError(403, "forbidden", "You do not have access to this workspace")
    if entry.user_id != user.id and role not in ("owner", "manager"):
        raise ApiError(403, "forbidden", "You can only delete your own time entries")
    session.delete(entry)
    session.commit()
    return Response(status_code=204)


@router.post("/api/tasks/{task_id}/timer/start", status_code=201, response_model=TimerOut)
def start_timer(
    task_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TimerOut:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    now = utcnow()
    timer, stopped_previous = time_service.start_timer(session, task, user, now)
    return time_service.serialize_timer(timer, now, stopped_previous=stopped_previous)


@router.post("/api/tasks/{task_id}/timer/stop", response_model=TimerStopResponse)
def stop_timer(
    task_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TimerStopResponse:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    now = utcnow()
    timer, entry = time_service.stop_timer(session, task, user, now)
    return TimerStopResponse(
        timer=time_service.serialize_timer(timer, now, stopped_previous=False),
        time_entry=time_service.serialize_time_entry(session, entry),
    )


@router.get("/api/timers/active", response_model=ActiveTimerResponse)
def active_timer(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ActiveTimerResponse:
    timer = time_service.running_timer_for_user(session, user.id)
    if timer is None:
        return ActiveTimerResponse(timer=None)
    return ActiveTimerResponse(timer=time_service.serialize_timer(timer, utcnow(), stopped_previous=False))
