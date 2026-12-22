from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import GlobalRole, Project, Task, User, Workspace, WorkspaceMember, WorkspaceRole

ROLE_ORDER: dict[WorkspaceRole, int] = {
    WorkspaceRole.MEMBER: 1,
    WorkspaceRole.MANAGER: 2,
    WorkspaceRole.OWNER: 3,
}


def parse_uuid(value: str, resource: str) -> uuid.UUID:
    """A malformed id in a path is a missing resource, not a validation error."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ApiError(404, "not_found", f"{resource} not found") from None


def effective_role(user: User, membership: WorkspaceMember | None) -> WorkspaceRole | None:
    if membership is None:
        return None
    if user.role == GlobalRole.PROJECT_MANAGER and membership.role == WorkspaceRole.MEMBER:
        return WorkspaceRole.MANAGER
    return membership.role


def find_membership(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceMember | None:
    return session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )


def workspace_manager_ids(session: Session, workspace_id: uuid.UUID) -> list[uuid.UUID]:
    """Every member whose *effective* workspace role is owner or manager.

    A global `project_manager` whose stored membership role is `member` is treated as a
    workspace manager (docs/architecture.md 4), so they are included here as well.
    """
    return list(
        session.scalars(
            select(WorkspaceMember.user_id)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                or_(
                    WorkspaceMember.role.in_([WorkspaceRole.OWNER, WorkspaceRole.MANAGER]),
                    User.role == GlobalRole.PROJECT_MANAGER,
                ),
            )
        ).all()
    )


def require_global_role(user: User, *roles: GlobalRole) -> None:
    if user.role not in roles:
        raise ApiError(403, "forbidden", "This action requires a different account role")


def resolve_workspace(
    session: Session,
    workspace_id: uuid.UUID,
    user: User,
    min_role: WorkspaceRole | None = None,
) -> tuple[Workspace, WorkspaceMember, WorkspaceRole]:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise ApiError(404, "not_found", "Workspace not found")
    membership = find_membership(session, workspace.id, user.id)
    role = effective_role(user, membership)
    if role is None or membership is None:
        raise ApiError(403, "forbidden", "You do not have access to this workspace")
    if min_role is not None and ROLE_ORDER[role] < ROLE_ORDER[min_role]:
        raise ApiError(
            403,
            "forbidden",
            f"This action requires the workspace role {min_role.value} or higher",
        )
    return workspace, membership, role


def resolve_project(
    session: Session,
    project_id: uuid.UUID,
    user: User,
    min_role: WorkspaceRole | None = None,
) -> tuple[Project, Workspace, WorkspaceRole]:
    project = session.get(Project, project_id)
    if project is None:
        raise ApiError(404, "not_found", "Project not found")
    workspace, _membership, role = resolve_workspace(session, project.workspace_id, user, min_role)
    return project, workspace, role


def resolve_task(
    session: Session,
    task_id: uuid.UUID,
    user: User,
    min_role: WorkspaceRole | None = None,
) -> tuple[Task, Project, Workspace, WorkspaceRole]:
    task = session.get(Task, task_id)
    if task is None:
        raise ApiError(404, "not_found", "Task not found")
    project, workspace, role = resolve_project(session, task.project_id, user, min_role)
    return task, project, workspace, role
