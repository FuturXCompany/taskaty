from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User, WorkspaceMember, WorkspaceRole
from ..schemas.common import Page
from ..schemas.workspace import (
    MemberInviteRequest,
    MemberRoleUpdateRequest,
    WorkspaceCreateRequest,
    WorkspaceMemberOut,
    WorkspaceOut,
    WorkspaceUpdateRequest,
)
from ..security import get_current_user
from ..services import workspaces as workspace_service
from ..services.rbac import parse_uuid, resolve_workspace

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


@router.post("", status_code=201, response_model=WorkspaceOut)
def create_workspace(
    payload: WorkspaceCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace = workspace_service.create_workspace(
        session, user, payload.name, payload.description
    )
    return workspace_service.serialize_workspace(session, workspace, WorkspaceRole.OWNER)


@router.get("", response_model=Page[WorkspaceOut])
def list_workspaces(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    items, total = workspace_service.list_workspaces(session, user, limit=limit, offset=offset)
    return {
        "items": [
            workspace_service.serialize_workspace(session, workspace, role)
            for workspace, role in items
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(
    workspace_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user
    )
    return workspace_service.serialize_workspace(session, workspace, role)


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.MANAGER
    )
    workspace = workspace_service.update_workspace(
        session, workspace, payload.model_dump(exclude_unset=True)
    )
    return workspace_service.serialize_workspace(session, workspace, role)


@router.delete("/{workspace_id}", status_code=204)
def delete_workspace(
    workspace_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, _role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.OWNER
    )
    workspace_service.delete_workspace(session, workspace, request.app.state.settings)
    return Response(status_code=204)


@router.get("/{workspace_id}/members", response_model=Page[WorkspaceMemberOut])
def list_members(
    workspace_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, _role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user
    )
    base = select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    members = list(
        session.scalars(
            base.order_by(WorkspaceMember.created_at.asc(), WorkspaceMember.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return {
        "items": [workspace_service.serialize_member(session, item) for item in members],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/{workspace_id}/members", status_code=201, response_model=WorkspaceMemberOut)
def invite_member(
    workspace_id: str,
    payload: MemberInviteRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.MANAGER
    )
    membership = workspace_service.invite_member(
        session, workspace, role, email=str(payload.email), role=payload.role
    )
    return workspace_service.serialize_member(session, membership)


@router.patch("/{workspace_id}/members/{user_id}", response_model=WorkspaceMemberOut)
def update_member_role(
    workspace_id: str,
    user_id: str,
    payload: MemberRoleUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.MANAGER
    )
    membership = workspace_service.update_member_role(
        session,
        workspace,
        role,
        parse_uuid(user_id, "Workspace member"),
        payload.role,
    )
    return workspace_service.serialize_member(session, membership)


@router.delete("/{workspace_id}/members/{user_id}", status_code=204)
def remove_member(
    workspace_id: str,
    user_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    workspace, _membership, role = resolve_workspace(
        session, parse_uuid(workspace_id, "Workspace"), user, WorkspaceRole.MANAGER
    )
    workspace_service.remove_member(
        session, workspace, role, parse_uuid(user_id, "Workspace member")
    )
    return Response(status_code=204)
