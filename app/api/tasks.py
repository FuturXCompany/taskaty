from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import TaskAttachment, TaskPriority, TaskStatus, User
from ..schemas.common import Page
from ..schemas.task import (
    AttachmentOut,
    BoardOut,
    DependencyCreateRequest,
    TaskCardOut,
    TaskCreateRequest,
    TaskDetailOut,
    TaskStatusUpdateRequest,
    TaskUpdateRequest,
)
from ..security import get_current_user
from ..services import attachments as attachment_service
from ..services import board as board_service
from ..services import tasks as task_service
from ..services.rbac import parse_uuid, resolve_project, resolve_task

router = APIRouter(prefix="/api", tags=["tasks"])


def _field_error(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": field, "message": message}],
    )


def _optional_uuid(value: str | None, field: str) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        raise _field_error(field, "must be a valid identifier") from None


@router.post("/projects/{project_id}/tasks", status_code=201, response_model=TaskDetailOut)
def create_task(
    project_id: str,
    payload: TaskCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user
    )
    task = task_service.create_task(session, project, workspace, user, payload)
    return task_service.serialize_task_detail(session, task)


@router.get("/projects/{project_id}/tasks", response_model=Page[TaskCardOut])
def list_tasks(
    project_id: str,
    view: str = "list",
    sort: str | None = None,
    order: str | None = None,
    status: TaskStatus | None = None,
    priority: TaskPriority | None = None,
    assignee_id: str | None = None,
    milestone_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    if view not in {"list", "timeline"}:
        raise _field_error("view", "must be one of: list, timeline")
    sort_value = sort or "due_date"
    if sort_value not in {"due_date", "priority", "status", "created_at"}:
        raise _field_error("sort", "must be one of: due_date, priority, status, created_at")
    order_value = order or "asc"
    if order_value not in {"asc", "desc"}:
        raise _field_error("order", "must be one of: asc, desc")

    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user
    )
    cards, total = board_service.list_cards(
        session,
        project,
        sort=sort_value,
        order=order_value,
        status=status,
        priority=priority,
        assignee_id=_optional_uuid(assignee_id, "assignee_id"),
        milestone_id=_optional_uuid(milestone_id, "milestone_id"),
        limit=limit,
        offset=offset,
    )
    return {"items": cards, "total": total, "limit": limit, "offset": offset}


@router.get("/projects/{project_id}/board", response_model=BoardOut)
def get_board(
    project_id: str,
    milestone_id: str | None = None,
    assignee_id: str | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user
    )
    return board_service.build_board(
        session,
        project,
        milestone_id=_optional_uuid(milestone_id, "milestone_id"),
        assignee_id=_optional_uuid(assignee_id, "assignee_id"),
    )


@router.get("/tasks/{task_id}", response_model=TaskDetailOut)
def get_task(
    task_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    return task_service.serialize_task_detail(session, task)


@router.patch("/tasks/{task_id}", response_model=TaskDetailOut)
def update_task(
    task_id: str,
    payload: TaskUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, project, workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    task = task_service.update_task(session, task, project, workspace, user, payload)
    return task_service.serialize_task_detail(session, task)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    task_service.delete_task(session, task, request.app.state.settings)
    return Response(status_code=204)


@router.patch("/tasks/{task_id}/status", response_model=TaskDetailOut)
def update_task_status(
    task_id: str,
    payload: TaskStatusUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, project, workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    task = task_service.change_status(
        session, task, project, workspace, user, payload.status, payload.note
    )
    return task_service.serialize_task_detail(session, task)


@router.post("/tasks/{task_id}/dependencies", status_code=201, response_model=TaskDetailOut)
def add_dependency(
    task_id: str,
    payload: DependencyCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    task = task_service.add_dependency(session, task, payload.depends_on_task_id)
    return task_service.serialize_task_detail(session, task)


@router.delete("/tasks/{task_id}/dependencies/{depends_on_task_id}", response_model=TaskDetailOut)
def remove_dependency(
    task_id: str,
    depends_on_task_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    task = task_service.remove_dependency(
        session, task, parse_uuid(depends_on_task_id, "Task")
    )
    return task_service.serialize_task_detail(session, task)


@router.post("/tasks/{task_id}/attachments", status_code=201, response_model=AttachmentOut)
async def upload_attachment(
    task_id: str,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    settings = request.app.state.settings
    data = await file.read(settings.max_attachment_bytes + 1)
    attachment = attachment_service.store_attachment(
        session,
        task.id,
        user.id,
        filename=file.filename,
        content_type=file.content_type,
        data=data,
        settings=settings,
    )
    return attachment_service.serialize_attachment(attachment)


@router.get("/tasks/{task_id}/attachments", response_model=Page[AttachmentOut])
def list_attachments(
    task_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    task, _project, _workspace, _role = resolve_task(
        session, parse_uuid(task_id, "Task"), user
    )
    base = select(TaskAttachment).where(TaskAttachment.task_id == task.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return {
        "items": [attachment_service.serialize_attachment(item) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/attachments/{attachment_id}", response_model=AttachmentOut)
def get_attachment(
    attachment_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    attachment = session.get(TaskAttachment, parse_uuid(attachment_id, "Attachment"))
    if attachment is None:
        raise ApiError(404, "not_found", "Attachment not found")
    resolve_task(session, attachment.task_id, user)
    return attachment_service.serialize_attachment(attachment)


@router.get("/attachments/{attachment_id}/content")
def get_attachment_content(
    attachment_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    attachment = session.get(TaskAttachment, parse_uuid(attachment_id, "Attachment"))
    if attachment is None:
        raise ApiError(404, "not_found", "Attachment not found")
    resolve_task(session, attachment.task_id, user)
    path = attachment_service.attachment_path(
        request.app.state.settings, attachment.storage_key
    )
    if not path.is_file():
        raise ApiError(404, "not_found", "Attachment content not found")
    return Response(
        content=path.read_bytes(),
        media_type=attachment.content_type,
        headers={"Content-Disposition": f'inline; filename="{attachment.filename}"'},
    )
