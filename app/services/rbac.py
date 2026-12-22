"""Effective-role resolution and the permission guards used by every router."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import GlobalRole, Project, Task, User, Workspace, WorkspaceMember, WorkspaceRole

ROLE_ORDER = {"member": 0, "manager": 1, "owner": 2}


def effective_role(session: Session, user: User, workspace_id: uuid.UUID) -> str | None:
    """Resolve the caller's effective role in a workspace.

    ``None`` means the caller is not a member. A global ``project_manager`` whose
    stored membership role is ``member`` is promoted to ``manager``.
    """
    membership = session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if membership is None:
        return None
    if user.role == GlobalRole.PROJECT_MANAGER.value and membership.role == WorkspaceRole.MEMBER.value:
        return WorkspaceRole.MANAGER.value
    return membership.role


def require_workspace_role(
    session: Session,
    user: User,
    workspace_id: uuid.UUID,
    min_role: str = "member",
) -> str:
    role = effective_role(session, user, workspace_id)
    if role is None:
        raise ApiError(403, "forbidden", "You do not have access to this workspace")
    if ROLE_ORDER[role] < ROLE_ORDER[min_role]:
        raise ApiError(403, "forbidden", "Your role in this workspace does not allow this action")
    return role


def get_workspace_or_404(session: Session, workspace_id: uuid.UUID) -> Workspace:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise ApiError(404, "not_found", "Workspace not found")
    return workspace


def get_project_or_404(session: Session, project_id: uuid.UUID) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise ApiError(404, "not_found", "Project not found")
    return project


def get_task_or_404(session: Session, task_id: uuid.UUID) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise ApiError(404, "not_found", "Task not found")
    return task


def require_project_role(
    session: Session,
    user: User,
    project_id: uuid.UUID,
    min_role: str = "member",
) -> tuple[Project, str]:
    project = get_project_or_404(session, project_id)
    role = require_workspace_role(session, user, project.workspace_id, min_role)
    return project, role


def require_task_role(
    session: Session,
    user: User,
    task_id: uuid.UUID,
    min_role: str = "member",
) -> tuple[Task, Project, str]:
    task = get_task_or_404(session, task_id)
    project = session.get(Project, task.project_id)
    if project is None:  # pragma: no cover - defensive, the FK guarantees the project
        raise ApiError(404, "not_found", "Project not found")
    role = require_workspace_role(session, user, project.workspace_id, min_role)
    return task, project, role
