"""Workspace and membership endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..errors import ApiError
from ..models import (
    Project,
    Task,
    TaskAssignee,
    TaskAttachment,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from ..schemas.common import Page
from ..schemas.workspace import (
    MemberInvite,
    MemberRoleUpdate,
    WorkspaceCreate,
    WorkspaceMemberOut,
    WorkspaceOut,
    WorkspaceUpdate,
)
from ..security import get_current_user
from ..services.rbac import (
    effective_role,
    get_workspace_or_404,
    require_workspace_role,
)
from ..services.time_tracking import stop_running_timers_for_tasks

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


def serialize_workspace(session: Session, workspace: Workspace, user: User) -> WorkspaceOut:
    member_count = session.scalar(
        select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == workspace.id)
    ) or 0
    project_count = session.scalar(select(func.count(Project.id)).where(Project.workspace_id == workspace.id)) or 0
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        description=workspace.description,
        owner_id=workspace.owner_id,
        role=effective_role(session, user, workspace.id) or WorkspaceRole.MEMBER.value,
        member_count=member_count,
        project_count=project_count,
        created_at=workspace.created_at,
    )


def serialize_member(member: WorkspaceMember, user: User) -> WorkspaceMemberOut:
    return WorkspaceMemberOut(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        joined_at=member.created_at,
    )


def _owner_count(session: Session, workspace_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count(WorkspaceMember.id)).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER.value,
            )
        )
        or 0
    )


@router.post("", status_code=201, response_model=WorkspaceOut)
def create_workspace(
    payload: WorkspaceCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkspaceOut:
    now = utcnow()
    workspace = Workspace(
        name=payload.name,
        description=payload.description,
        owner_id=user.id,
        created_at=now,
        updated_at=now,
    )
    session.add(workspace)
    session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id,
            role=WorkspaceRole.OWNER.value,
            created_at=now,
        )
    )
    session.commit()
    return serialize_workspace(session, workspace, user)


@router.get("", response_model=Page[WorkspaceOut])
def list_workspaces(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[WorkspaceOut]:
    base = (
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(base.order_by(Workspace.created_at.asc(), Workspace.id.asc()).limit(limit).offset(offset)).all()
    )
    return Page[WorkspaceOut](
        items=[serialize_workspace(session, workspace, user) for workspace in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkspaceOut:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "member")
    return serialize_workspace(session, workspace, user)


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
def update_workspace(
    workspace_id: uuid.UUID,
    payload: WorkspaceUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkspaceOut:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "manager")
    provided = payload.model_fields_set
    if "name" in provided and payload.name is not None:
        workspace.name = payload.name
    if "description" in provided:
        workspace.description = payload.description
    workspace.updated_at = utcnow()
    session.commit()
    return serialize_workspace(session, workspace, user)


@router.delete("/{workspace_id}", status_code=204, response_class=Response)
def delete_workspace(
    workspace_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "owner")
    storage_keys = list(
        session.scalars(
            select(TaskAttachment.storage_key)
            .join(Task, Task.id == TaskAttachment.task_id)
            .join(Project, Project.id == Task.project_id)
            .where(Project.workspace_id == workspace.id)
        ).all()
    )
    session.delete(workspace)
    session.commit()
    base = Path(request.app.state.settings.attachment_dir)
    for key in storage_keys:
        try:
            (base / key).unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best effort cleanup
            pass
    return Response(status_code=204)


@router.get("/{workspace_id}/members", response_model=Page[WorkspaceMemberOut])
def list_members(
    workspace_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Page[WorkspaceMemberOut]:
    workspace = get_workspace_or_404(session, workspace_id)
    require_workspace_role(session, user, workspace.id, "member")
    base = (
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace.id)
    )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.execute(
        base.order_by(User.display_name.asc(), WorkspaceMember.id.asc()).limit(limit).offset(offset)
    ).all()
    return Page[WorkspaceMemberOut](
        items=[serialize_member(member, member_user) for member, member_user in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{workspace_id}/members", status_code=201, response_model=WorkspaceMemberOut)
def invite_member(
    workspace_id: uuid.UUID,
    payload: MemberInvite,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkspaceMemberOut:
    workspace = get_workspace_or_404(session, workspace_id)
    caller_role = require_workspace_role(session, user, workspace.id, "manager")
    if payload.role == WorkspaceRole.OWNER and caller_role != WorkspaceRole.OWNER.value:
        raise ApiError(403, "forbidden", "Only a workspace owner can grant the owner role")
    invitee = session.scalar(select(User).where(User.email == payload.email))
    if invitee is None:
        raise ApiError(404, "not_found", "No Taskaty account uses that email address")
    existing = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == invitee.id,
        )
    )
    if existing is not None:
        raise ApiError(409, "conflict", "That user is already a member of this workspace")
    member = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=invitee.id,
        role=payload.role.value,
        created_at=utcnow(),
    )
    session.add(member)
    session.commit()
    return serialize_member(member, invitee)


@router.patch("/{workspace_id}/members/{user_id}", response_model=WorkspaceMemberOut)
def update_member_role(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemberRoleUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkspaceMemberOut:
    workspace = get_workspace_or_404(session, workspace_id)
    caller_role = require_workspace_role(session, user, workspace.id, "manager")
    member = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise ApiError(404, "not_found", "Workspace member not found")
    if caller_role != WorkspaceRole.OWNER.value:
        if member.role == WorkspaceRole.OWNER.value:
            raise ApiError(403, "forbidden", "Only a workspace owner can change an owner's role")
        if payload.role == WorkspaceRole.OWNER.value:
            raise ApiError(403, "forbidden", "Only a workspace owner can grant the owner role")
    if member.role == WorkspaceRole.OWNER.value and payload.role != WorkspaceRole.OWNER:
        if _owner_count(session, workspace.id) <= 1:
            raise ApiError(409, "conflict", "A workspace must keep at least one owner")
    member.role = payload.role.value
    session.commit()
    member_user = session.get(User, member.user_id)
    return serialize_member(member, member_user)


@router.delete("/{workspace_id}/members/{user_id}", status_code=204, response_class=Response)
def remove_member(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    workspace = get_workspace_or_404(session, workspace_id)
    caller_role = require_workspace_role(session, user, workspace.id, "manager")
    member = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        raise ApiError(404, "not_found", "Workspace member not found")
    if member.role == WorkspaceRole.OWNER.value:
        if caller_role != WorkspaceRole.OWNER.value:
            raise ApiError(403, "forbidden", "Only a workspace owner can remove an owner")
        if _owner_count(session, workspace.id) <= 1:
            raise ApiError(409, "conflict", "A workspace must keep at least one owner")

    task_ids = list(
        session.scalars(
            select(Task.id)
            .join(Project, Project.id == Task.project_id)
            .where(Project.workspace_id == workspace.id)
        ).all()
    )
    if task_ids:
        session.execute(
            delete(TaskAssignee).where(
                TaskAssignee.user_id == user_id,
                TaskAssignee.task_id.in_(task_ids),
            )
        )
        stop_running_timers_for_tasks(session, user_id, task_ids, utcnow())
    session.delete(member)
    session.commit()
    return Response(status_code=204)
