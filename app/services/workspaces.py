from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import (
    Project,
    Task,
    TaskAssignee,
    TaskAttachment,
    Timer,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from ..models.base import iso_utc, utcnow
from .attachments import delete_attachment_files
from .rbac import find_membership
from .time_tracking import _stop_timer_row
from .users import find_user_by_email


def _name_error(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": field, "message": message}],
    )


def validate_name(value: str | None, field: str = "name") -> str:
    name = (value or "").strip()
    if not name:
        raise _name_error(field, "must not be empty")
    if len(name) > 160:
        raise _name_error(field, "must be at most 160 characters")
    return name


def serialize_workspace(session: Session, workspace: Workspace, role: WorkspaceRole) -> dict:
    member_count = (
        session.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace.id)
        )
        or 0
    )
    project_count = (
        session.scalar(
            select(func.count()).select_from(Project).where(Project.workspace_id == workspace.id)
        )
        or 0
    )
    return {
        "id": str(workspace.id),
        "name": workspace.name,
        "description": workspace.description,
        "owner_id": str(workspace.owner_id),
        "role": role,
        "member_count": member_count,
        "project_count": project_count,
        "created_at": iso_utc(workspace.created_at),
    }


def serialize_member(session: Session, membership: WorkspaceMember) -> dict:
    user = session.get(User, membership.user_id)
    return {
        "user_id": str(membership.user_id),
        "email": user.email if user is not None else "",
        "display_name": user.display_name if user is not None else "Unknown",
        "role": membership.role,
        "joined_at": iso_utc(membership.created_at),
    }


def create_workspace(
    session: Session, actor: User, name: str, description: str | None
) -> Workspace:
    now = utcnow()
    workspace = Workspace(
        name=validate_name(name),
        description=description,
        owner_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    session.add(workspace)
    session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=actor.id,
            role=WorkspaceRole.OWNER,
            created_at=now,
        )
    )
    session.commit()
    return workspace


def update_workspace(
    session: Session, workspace: Workspace, data: dict
) -> Workspace:
    if "name" in data and data["name"] is not None:
        workspace.name = validate_name(data["name"])
    if "description" in data:
        workspace.description = data["description"]
    workspace.updated_at = utcnow()
    session.commit()
    return workspace


def list_workspaces(
    session: Session, user: User, *, limit: int, offset: int
) -> tuple[list[tuple[Workspace, WorkspaceRole]], int]:
    from .rbac import effective_role

    base = (
        select(Workspace, WorkspaceMember)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
    )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.execute(
        base.order_by(Workspace.created_at.asc(), Workspace.id.asc()).limit(limit).offset(offset)
    ).all()
    items: list[tuple[Workspace, WorkspaceRole]] = []
    for workspace, membership in rows:
        role = effective_role(user, membership)
        if role is not None:
            items.append((workspace, role))
    return items, total


def invite_member(
    session: Session,
    workspace: Workspace,
    actor_role: WorkspaceRole,
    *,
    email: str,
    role: WorkspaceRole,
) -> WorkspaceMember:
    if role == WorkspaceRole.OWNER and actor_role != WorkspaceRole.OWNER:
        raise ApiError(403, "forbidden", "Only a workspace owner can grant the owner role")
    user = find_user_by_email(session, email)
    if user is None:
        raise ApiError(404, "not_found", "No Taskaty account uses that email address")
    if find_membership(session, workspace.id, user.id) is not None:
        raise ApiError(409, "conflict", "That user is already a member of this workspace")
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.id,
        role=role,
        created_at=utcnow(),
    )
    session.add(membership)
    session.commit()
    return membership


def _owner_count(session: Session, workspace_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
            )
        )
        or 0
    )


def update_member_role(
    session: Session,
    workspace: Workspace,
    actor_role: WorkspaceRole,
    target_user_id: uuid.UUID,
    role: WorkspaceRole,
) -> WorkspaceMember:
    membership = find_membership(session, workspace.id, target_user_id)
    if membership is None:
        raise ApiError(404, "not_found", "Workspace member not found")
    if membership.role == WorkspaceRole.OWNER and actor_role != WorkspaceRole.OWNER:
        raise ApiError(403, "forbidden", "Only a workspace owner can change an owner's role")
    if role == WorkspaceRole.OWNER and actor_role != WorkspaceRole.OWNER:
        raise ApiError(403, "forbidden", "Only a workspace owner can grant the owner role")
    if membership.role == WorkspaceRole.OWNER and role != WorkspaceRole.OWNER:
        if _owner_count(session, workspace.id) <= 1:
            raise ApiError(409, "conflict", "A workspace must keep at least one owner")
    membership.role = role
    session.commit()
    return membership


def remove_member(
    session: Session,
    workspace: Workspace,
    actor_role: WorkspaceRole,
    target_user_id: uuid.UUID,
) -> None:
    membership = find_membership(session, workspace.id, target_user_id)
    if membership is None:
        raise ApiError(404, "not_found", "Workspace member not found")
    if membership.role == WorkspaceRole.OWNER and actor_role != WorkspaceRole.OWNER:
        raise ApiError(403, "forbidden", "Only a workspace owner can remove an owner")
    if membership.role == WorkspaceRole.OWNER and _owner_count(session, workspace.id) <= 1:
        raise ApiError(409, "conflict", "A workspace must keep at least one owner")

    now = utcnow()
    project_ids = select(Project.id).where(Project.workspace_id == workspace.id)
    task_ids = select(Task.id).where(Task.project_id.in_(project_ids))

    session.execute(
        delete(TaskAssignee).where(
            TaskAssignee.user_id == target_user_id, TaskAssignee.task_id.in_(task_ids)
        )
    )
    running_timers = list(
        session.scalars(
            select(Timer).where(
                Timer.user_id == target_user_id,
                Timer.stopped_at.is_(None),
                Timer.task_id.in_(task_ids),
            )
        ).all()
    )
    for timer in running_timers:
        _stop_timer_row(session, timer, now)

    session.delete(membership)
    session.commit()


def delete_workspace(session: Session, workspace: Workspace, settings) -> None:
    project_ids = select(Project.id).where(Project.workspace_id == workspace.id)
    task_ids = select(Task.id).where(Task.project_id.in_(project_ids))
    storage_keys = list(
        session.scalars(
            select(TaskAttachment.storage_key).where(TaskAttachment.task_id.in_(task_ids))
        ).all()
    )
    session.delete(workspace)
    session.commit()
    delete_attachment_files(settings, storage_keys)
