"""Project and milestone endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..errors import ApiError
from ..models import Milestone, Project, Task, TaskAttachment, TaskStatus, User
from ..schemas.common import Page
from ..schemas.project import (
    MilestoneCreate,
    MilestoneOut,
    MilestoneUpdate,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
    ProjectUpdate,
)
from ..security import get_current_user
from ..services.rbac import (
    get_project_or_404,
    get_workspace_or_404,
    require_project_role,
    require_workspace_role,
)

router = APIRouter(tags=["projects"])


def _task_counts(session: Session, project_id: uuid.UUID) -> tuple[int, int]:
    total = session.scalar(select(func.count(Task.id)).where(Task.project_id == project_id)) or 0
    completed = (
        session.scalar(
            select(func.count(Task.id)).where(
                Task.project_id == project_id, Task.status == TaskStatus.COMPLETED.value
            )
        )
        or 0
    )
    return total, completed


def _milestone_out(session: Session, milestone: Milestone) -> MilestoneOut:
    task_count = session.scalar(select(func.count(Task.id)).where(Task.milestone_id == milestone.id)) or 0
    return MilestoneOut(
        id=milestone.id,
        title=milestone.title,
        target_date=milestone.target_date,
        task_count=task_count,
    )


def serialize_project(session: Session, project: Project, include_milestones: bool) -> ProjectOut:
    total, completed = _task_counts(session, project.id)
    milestones: list[MilestoneOut] = []
    if include_milestones:
        rows = session.scalars(
            select(Milestone)
            .where(Milestone.project_id == project.id)
            .order_by(Milestone.target_date.asc(), Milestone.created_at.asc())
        ).all()
        milestones = [_milestone_out(session, milestone) for milestone in rows]
    return ProjectOut(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        description=project.description,
        target_deadline=project.target_deadline,
        task_count=total,
        completed_task_count=completed,
        milestones=milestones,
        created_at=project.created_at,
    )


def serialize_project_summary(session: Session, project: Project) -> ProjectSummary:
    total, completed = _task_counts(session, project.id)
    return ProjectSummary(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        description=project.description,
        target_deadline=project.target_deadline,
        task_count=total,
        completed_task_count=completed,
        created_at=project.created_at,
    )


@router.get("/api/workspaces/{workspace_id}/projects", response_model=Page[ProjectSummary])
def list_projects(
    workspace_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[ProjectSummary]:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "member")
    base = select(Project).where(Project.workspace_id == workspace.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(base.order_by(Project.created_at.asc(), Project.id.asc()).limit(limit).offset(offset)).all()
    )
    return Page[ProjectSummary](
        items=[serialize_project_summary(session, project) for project in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/api/workspaces/{workspace_id}/projects", status_code=201, response_model=ProjectOut)
def create_project(
    workspace_id: uuid.UUID,
    payload: ProjectCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ProjectOut:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "manager")
    now = utcnow()
    project = Project(
        workspace_id=workspace.id,
        name=payload.name,
        description=payload.description,
        target_deadline=payload.target_deadline,
        created_by=user.id,
        created_at=now,
        updated_at=now,
    )
    session.add(project)
    session.commit()
    return serialize_project(session, project, include_milestones=True)


@router.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ProjectOut:
    project, _role = require_project_role(session, user, project_id, "member")
    return serialize_project(session, project, include_milestones=True)


@router.patch("/api/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ProjectOut:
    project, _role = require_project_role(session, user, project_id, "manager")
    provided = payload.model_fields_set
    if "name" in provided and payload.name is not None:
        project.name = payload.name
    if "description" in provided:
        project.description = payload.description
    if "target_deadline" in provided:
        project.target_deadline = payload.target_deadline
    project.updated_at = utcnow()
    session.commit()
    return serialize_project(session, project, include_milestones=True)


@router.delete("/api/projects/{project_id}", status_code=204, response_class=Response)
def delete_project(
    project_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    project, _role = require_project_role(session, user, project_id, "manager")
    storage_keys = list(
        session.scalars(
            select(TaskAttachment.storage_key)
            .join(Task, Task.id == TaskAttachment.task_id)
            .where(Task.project_id == project.id)
        ).all()
    )
    session.delete(project)
    session.commit()
    base = Path(request.app.state.settings.attachment_dir)
    for key in storage_keys:
        try:
            (base / key).unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best effort cleanup
            pass
    return Response(status_code=204)


@router.get("/api/projects/{project_id}/milestones", response_model=Page[MilestoneOut])
def list_milestones(
    project_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[MilestoneOut]:
    project, _role = require_project_role(session, user, project_id, "member")
    base = select(Milestone).where(Milestone.project_id == project.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(Milestone.target_date.asc(), Milestone.created_at.asc()).limit(limit).offset(offset)
        ).all()
    )
    return Page[MilestoneOut](
        items=[_milestone_out(session, milestone) for milestone in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/api/projects/{project_id}/milestones", status_code=201, response_model=MilestoneOut)
def create_milestone(
    project_id: uuid.UUID,
    payload: MilestoneCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MilestoneOut:
    project, _role = require_project_role(session, user, project_id, "manager")
    now = utcnow()
    milestone = Milestone(
        project_id=project.id,
        title=payload.title,
        target_date=payload.target_date,
        created_at=now,
        updated_at=now,
    )
    session.add(milestone)
    session.commit()
    return _milestone_out(session, milestone)


@router.patch("/api/milestones/{milestone_id}", response_model=MilestoneOut)
def update_milestone(
    milestone_id: uuid.UUID,
    payload: MilestoneUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MilestoneOut:
    milestone = session.get(Milestone, milestone_id)
    if milestone is None:
        raise ApiError(404, "not_found", "Milestone not found")
    require_project_role(session, user, milestone.project_id, "manager")
    provided = payload.model_fields_set
    if "title" in provided and payload.title is not None:
        milestone.title = payload.title
    if "target_date" in provided and payload.target_date is not None:
        milestone.target_date = payload.target_date
    milestone.updated_at = utcnow()
    session.commit()
    return _milestone_out(session, milestone)


@router.delete("/api/milestones/{milestone_id}", status_code=204, response_class=Response)
def delete_milestone(
    milestone_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    milestone = session.get(Milestone, milestone_id)
    if milestone is None:
        raise ApiError(404, "not_found", "Milestone not found")
    require_project_role(session, user, milestone.project_id, "manager")
    session.delete(milestone)
    session.commit()
    return Response(status_code=204)
