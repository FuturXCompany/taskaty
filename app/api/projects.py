from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import Milestone, Project, User, WorkspaceRole
from ..schemas.common import Page
from ..schemas.project import (
    MilestoneCreateRequest,
    MilestoneOut,
    MilestoneUpdateRequest,
    ProjectCreateRequest,
    ProjectOut,
    ProjectSummaryOut,
    ProjectUpdateRequest,
)
from ..security import get_current_user
from ..services import projects as project_service
from ..services.rbac import parse_uuid, resolve_project, resolve_workspace

router = APIRouter(prefix="/api", tags=["projects"])


@router.get("/workspaces/{workspace_id}/projects", response_model=Page[ProjectSummaryOut])
def list_projects(
    workspace_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, _role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user
    )
    base = select(Project).where(Project.workspace_id == workspace.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    projects = list(
        session.scalars(
            base.order_by(Project.created_at.asc(), Project.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    return {
        "items": [
            project_service.serialize_project(session, item, include_milestones=False)
            for item in projects
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/workspaces/{workspace_id}/projects", status_code=201, response_model=ProjectOut)
def create_project(
    workspace_id: str,
    payload: ProjectCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, _role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.MANAGER
    )
    project = project_service.create_project(
        session,
        workspace,
        user,
        name=payload.name,
        description=payload.description,
        target_deadline=payload.target_deadline,
    )
    return project_service.serialize_project(session, project, include_milestones=True)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user
    )
    return project_service.serialize_project(session, project, include_milestones=True)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    project = project_service.update_project(
        session, project, payload.model_dump(exclude_unset=True)
    )
    return project_service.serialize_project(session, project, include_milestones=True)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    project_service.delete_project(session, project, request.app.state.settings)
    return Response(status_code=204)


@router.get("/projects/{project_id}/milestones", response_model=Page[MilestoneOut])
def list_milestones(
    project_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user
    )
    base = select(Milestone).where(Milestone.project_id == project.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    milestones = list(
        session.scalars(
            base.order_by(Milestone.target_date.asc(), Milestone.created_at.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return {
        "items": [project_service.serialize_milestone(session, item) for item in milestones],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/projects/{project_id}/milestones", status_code=201, response_model=MilestoneOut)
def create_milestone(
    project_id: str,
    payload: MilestoneCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    milestone = project_service.create_milestone(
        session, project, title=payload.title, target_date=payload.target_date
    )
    return project_service.serialize_milestone(session, milestone)


@router.patch("/milestones/{milestone_id}", response_model=MilestoneOut)
def update_milestone(
    milestone_id: str,
    payload: MilestoneUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    milestone = session.get(Milestone, parse_uuid(milestone_id, "Milestone"))
    if milestone is None:
        raise ApiError(404, "not_found", "Milestone not found")
    resolve_project(session, milestone.project_id, user, WorkspaceRole.MANAGER)
    milestone = project_service.update_milestone(
        session, milestone, payload.model_dump(exclude_unset=True)
    )
    return project_service.serialize_milestone(session, milestone)


@router.delete("/milestones/{milestone_id}", status_code=204)
def delete_milestone(
    milestone_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    milestone = session.get(Milestone, parse_uuid(milestone_id, "Milestone"))
    if milestone is None:
        raise ApiError(404, "not_found", "Milestone not found")
    resolve_project(session, milestone.project_id, user, WorkspaceRole.MANAGER)
    project_service.delete_milestone(session, milestone)
    return Response(status_code=204)
