from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas.comment import ApprovalRequest, CommentCreateRequest, CommentOut
from ..schemas.common import Page
from ..schemas.task import TaskDetailOut
from ..security import get_current_user
from ..services import comments as comment_service
from ..services import tasks as task_service
from ..services.rbac import parse_uuid, resolve_task

router = APIRouter(prefix="/api/tasks", tags=["comments"])


@router.post("/{task_id}/comments", status_code=201, response_model=CommentOut)
def create_comment(
    task_id: str,
    payload: CommentCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, project, workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    comment = comment_service.create_comment(
        session,
        task,
        project,
        workspace,
        user,
        body=payload.body,
        is_blocker=payload.is_blocker,
    )
    return comment_service.serialize_comment(session, comment)


@router.get("/{task_id}/comments", response_model=Page[CommentOut])
def list_comments(
    task_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    items, total = comment_service.list_comments(session, task, limit=limit, offset=offset)
    return {
        "items": [comment_service.serialize_comment(session, item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/{task_id}/approve", response_model=TaskDetailOut)
def approve_task(
    task_id: str,
    payload: ApprovalRequest | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, project, workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    note = payload.note if payload is not None else None
    task = comment_service.approve_task(session, task, project, workspace, user, note)
    return task_service.serialize_task_detail(session, task)
