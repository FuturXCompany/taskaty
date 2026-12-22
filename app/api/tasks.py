"""Task, dependency, attachment, board and workflow endpoints."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import Project, Task, TaskAttachment, TaskPriority, TaskStatus, User
from ..schemas.common import Page
from ..schemas.task import (
    AttachmentOut,
    Board,
    DependencyCreate,
    TaskCard,
    TaskCreate,
    TaskDetail,
    TaskStatusUpdate,
    TaskUpdate,
)
from ..security import get_current_user
from ..services import attachments as attachment_service
from ..services import board as board_service
from ..services import tasks as task_service
from ..services.rbac import require_project_role, require_task_role, require_workspace_role

router = APIRouter(tags=["tasks"])


@router.post("/api/projects/{project_id}/tasks", status_code=201, response_model=TaskDetail)
def create_task(
    project_id: uuid.UUID,
    payload: TaskCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    project, _role = require_project_role(session, user, project_id, "member")
    task = task_service.create_task(session, project, user, payload)
    return task_service.serialize_task_detail(session, task)


@router.get("/api/projects/{project_id}/tasks", response_model=Page[TaskCard])
def list_tasks(
    project_id: uuid.UUID,
    view: Literal["list", "timeline"] = "list",
    sort: Literal["due_date", "priority", "status", "created_at"] | None = None,
    order: Literal["asc", "desc"] | None = None,
    status: TaskStatus | None = None,
    priority: TaskPriority | None = None,
    assignee_id: uuid.UUID | None = None,
    milestone_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[TaskCard]:
    project, _role = require_project_role(session, user, project_id, "member")
    cards, total = board_service.list_task_cards(
        session,
        project.id,
        sort=sort or "due_date",
        order=order or "asc",
        status=status.value if status else None,
        priority=priority.value if priority else None,
        assignee_id=assignee_id,
        milestone_id=milestone_id,
        limit=limit,
        offset=offset,
    )
    return Page[TaskCard](items=cards, total=total, limit=limit, offset=offset)


@router.get("/api/projects/{project_id}/board", response_model=Board)
def get_board(
    project_id: uuid.UUID,
    milestone_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Board:
    project, _role = require_project_role(session, user, project_id, "member")
    return board_service.build_board(session, project.id, milestone_id=milestone_id, assignee_id=assignee_id)


@router.get("/api/tasks/{task_id}", response_model=TaskDetail)
def get_task(
    task_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    return task_service.serialize_task_detail(session, task)


@router.patch("/api/tasks/{task_id}", response_model=TaskDetail)
def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    updated = task_service.update_task(session, task, payload)
    return task_service.serialize_task_detail(session, updated)


@router.delete("/api/tasks/{task_id}", status_code=204, response_class=Response)
def delete_task(
    task_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    task_service.delete_task(session, task, request.app.state.settings)
    return Response(status_code=204)


@router.patch("/api/tasks/{task_id}/status", response_model=TaskDetail)
def change_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    updated = task_service.change_status(session, task, user, payload.status.value, payload.note)
    return task_service.serialize_task_detail(session, updated)


@router.post("/api/tasks/{task_id}/dependencies", status_code=201, response_model=TaskDetail)
def add_dependency(
    task_id: uuid.UUID,
    payload: DependencyCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    updated = task_service.add_dependency(session, task, payload.depends_on_task_id)
    return task_service.serialize_task_detail(session, updated)


@router.delete("/api/tasks/{task_id}/dependencies/{depends_on_task_id}", response_model=TaskDetail)
def remove_dependency(
    task_id: uuid.UUID,
    depends_on_task_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TaskDetail:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    updated = task_service.remove_dependency(session, task, depends_on_task_id)
    return task_service.serialize_task_detail(session, updated)


@router.post("/api/tasks/{task_id}/attachments", status_code=201, response_model=AttachmentOut)
def upload_attachment(
    task_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AttachmentOut:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    data = file.file.read()
    attachment = attachment_service.save_attachment(
        session,
        task,
        user,
        file.filename,
        file.content_type,
        data,
        request.app.state.settings,
    )
    return attachment_service.serialize_attachment(attachment)


@router.get("/api/tasks/{task_id}/attachments", response_model=Page[AttachmentOut])
def list_attachments(
    task_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[AttachmentOut]:
    task, _project, _role = require_task_role(session, user, task_id, "member")
    base = select(TaskAttachment).where(TaskAttachment.task_id == task.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(TaskAttachment.created_at.asc(), TaskAttachment.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    return Page[AttachmentOut](
        items=[attachment_service.serialize_attachment(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/api/attachments/{attachment_id}", response_model=AttachmentOut)
def get_attachment(
    attachment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AttachmentOut:
    attachment = session.get(TaskAttachment, attachment_id)
    if attachment is None:
        raise ApiError(404, "not_found", "Attachment not found")
    task = session.get(Task, attachment.task_id)
    project = session.get(Project, task.project_id)
    require_workspace_role(session, user, project.workspace_id, "member")
    return attachment_service.serialize_attachment(attachment)


@router.get("/api/attachments/{attachment_id}/content")
def download_attachment(
    attachment_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    attachment = session.get(TaskAttachment, attachment_id)
    if attachment is None:
        raise ApiError(404, "not_found", "Attachment not found")
    task = session.get(Task, attachment.task_id)
    project = session.get(Project, task.project_id)
    require_workspace_role(session, user, project.workspace_id, "member")
    path = attachment_service.attachment_path(request.app.state.settings, attachment)
    if not path.is_file():
        raise ApiError(404, "not_found", "Attachment content not found")
    safe_name = attachment.filename.replace('"', "")
    return Response(
        content=path.read_bytes(),
        media_type=attachment.content_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )
