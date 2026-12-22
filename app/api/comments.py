"""Comment, mention, blocker and quick-approval endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas.comment import ApprovalCreate, CommentCreate, CommentOut
from ..schemas.common import Page
from ..schemas.task import TaskDetail
from ..security import get_current_user
from ..services import comments as comment_service
from ..services import tasks as task_service
from ..services.rbac import require_task_role

router = APIRouter(tags=["comments"])


@router.post("/api/tasks/{task_id}/comments", status_code=201, response_model=CommentOut)
def create_comment(
    task_id: uuid.UUID,
    payload: CommentCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CommentOut:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    comment = comment_service.create_comment(session, task, user, payload)
    return comment_service.serialize_comment(session, comment)


@router.get("/api/tasks/{task_id}/comments", response_model=Page[CommentOut])
def list_comments(
    task_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[CommentOut]:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    items, total = comment_service.list_comments(session, task.id, limit, offset)
    return Page[CommentOut](
        items=[comment_service.serialize_comment(session, comment) for comment in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/api/tasks/{task_id}/approve", response_model=TaskDetail)
def approve_task(
    task_id: uuid.UUID,
    payload: ApprovalCreate | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    note = payload.note if payload is not None else None
    updated = task_service.approve_task(session, task, user, note)
    return task_service.serialize_task_detail(session, updated)
