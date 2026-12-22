from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import (
    Comment,
    Milestone,
    NotificationType,
    Project,
    Task,
    TaskApproval,
    TaskAssignee,
    TaskAttachment,
    TaskDependency,
    TaskPriority,
    TaskStatus,
    TaskStatusChange,
    TimeEntry,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from ..models.base import as_utc, iso_utc, utcnow
from . import notifications as notification_service
from .attachments import delete_attachment_files, serialize_attachment_summary
from .events import publish

MAX_ESTIMATE_HOURS = Decimal("9999.99")


def field_error(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": field, "message": message}],
    )


def validate_title(value: str | None) -> str:
    title = (value or "").strip()
    if not title:
        raise field_error("title", "must not be empty")
    if len(title) > 200:
        raise field_error("title", "must be at most 200 characters")
    return title


def validate_estimate(value: float | None) -> Decimal | None:
    if value is None:
        return None
    estimate = Decimal(str(value))
    if estimate < 0:
        raise field_error("estimate_hours", "must be zero or greater")
    if estimate > MAX_ESTIMATE_HOURS:
        raise field_error("estimate_hours", "must be at most 9999.99")
    return estimate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_milestone(
    session: Session, project_id: uuid.UUID, milestone_id: uuid.UUID | None
) -> uuid.UUID | None:
    if milestone_id is None:
        return None
    milestone = session.get(Milestone, milestone_id)
    if milestone is None or milestone.project_id != project_id:
        raise field_error("milestone_id", "milestone does not belong to this project")
    return milestone.id


def validate_assignees(
    session: Session, workspace_id: uuid.UUID, assignee_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(assignee_ids or []))
    if not unique_ids:
        return []
    member_ids = set(
        session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id.in_(unique_ids),
            )
        ).all()
    )
    if any(user_id not in member_ids for user_id in unique_ids):
        raise field_error("assignee_ids", "every assignee must be a member of this workspace")
    return unique_ids


def compute_overdue(task: Task, now: datetime) -> bool:
    if task.status == TaskStatus.COMPLETED:
        return False
    due = as_utc(task.due_date)
    if due is None:
        return False
    return due < now


def assignee_ids_for(session: Session, task_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.scalars(select(TaskAssignee.user_id).where(TaskAssignee.task_id == task_id)).all()
    )


def workspace_manager_ids(session: Session, workspace_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role.in_([WorkspaceRole.OWNER, WorkspaceRole.MANAGER]),
            )
        ).all()
    )


def dependency_closure(session: Session, start_id: uuid.UUID) -> set[uuid.UUID]:
    """Every task reachable from start_id by following prerequisite links."""
    seen: set[uuid.UUID] = set()
    frontier = [start_id]
    while frontier:
        current = frontier.pop()
        next_ids = session.scalars(
            select(TaskDependency.depends_on_task_id).where(TaskDependency.task_id == current)
        ).all()
        for next_id in next_ids:
            if next_id not in seen:
                seen.add(next_id)
                frontier.append(next_id)
    return seen


def create_task(
    session: Session, project: Project, workspace: Workspace, actor: User, payload
) -> Task:
    now = utcnow()
    title = validate_title(payload.title)
    estimate = validate_estimate(payload.estimate_hours)
    milestone_id = validate_milestone(session, project.id, payload.milestone_id)

    parent: Task | None = None
    if payload.parent_task_id is not None:
        parent = session.get(Task, payload.parent_task_id)
        if parent is None:
            raise field_error("parent_task_id", "parent task does not exist")
        if parent.project_id != project.id:
            raise field_error(
                "parent_task_id", "a subtask must belong to the same project as its parent"
            )
        if parent.parent_task_id is not None:
            raise field_error("parent_task_id", "nesting is limited to one level")
        if milestone_id is None:
            milestone_id = parent.milestone_id

    assignee_ids = validate_assignees(session, workspace.id, payload.assignee_ids)

    task = Task(
        project_id=project.id,
        milestone_id=milestone_id,
        parent_task_id=parent.id if parent is not None else None,
        title=title,
        description=payload.description,
        status=TaskStatus.TODO,
        priority=payload.priority,
        estimate_hours=estimate,
        start_date=payload.start_date,
        due_date=payload.due_date,
        is_overdue=False,
        created_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    task.is_overdue = compute_overdue(task, now)
    session.add(task)
    session.flush()

    for user_id in assignee_ids:
        session.add(TaskAssignee(task_id=task.id, user_id=user_id, assigned_at=now))
    if assignee_ids:
        notification_service.notify_users(
            session,
            assignee_ids,
            type=NotificationType.TASK_ASSIGNED,
            title=f"You were assigned to {task.title}",
            body=f"{actor.display_name} assigned you to this task",
            task_id=task.id,
            project_id=project.id,
            exclude=actor.id,
        )
    session.commit()
    publish(project.id, "task.created", {"task_id": str(task.id)})
    return task


def update_task(
    session: Session, task: Task, project: Project, workspace: Workspace, actor: User, payload
) -> Task:
    data = payload.model_dump(exclude_unset=True)
    now = utcnow()

    if "title" in data:
        task.title = validate_title(data["title"])
    if "description" in data:
        task.description = data["description"]
    if "priority" in data and data["priority"] is not None:
        task.priority = data["priority"]
    if "estimate_hours" in data:
        task.estimate_hours = validate_estimate(data["estimate_hours"])
    if "start_date" in data:
        task.start_date = data["start_date"]
    if "due_date" in data:
        task.due_date = data["due_date"]
    if "milestone_id" in data:
        task.milestone_id = validate_milestone(session, task.project_id, data["milestone_id"])
    if "parent_task_id" in data:
        new_parent_id = data["parent_task_id"]
        if new_parent_id is None:
            task.parent_task_id = None
        else:
            parent = session.get(Task, new_parent_id)
            if parent is None:
                raise field_error("parent_task_id", "parent task does not exist")
            if parent.id == task.id:
                raise field_error("parent_task_id", "a task cannot be its own parent")
            if parent.project_id != task.project_id:
                raise field_error(
                    "parent_task_id", "a subtask must belong to the same project as its parent"
                )
            if parent.parent_task_id is not None:
                raise field_error("parent_task_id", "nesting is limited to one level")
            children = (
                session.scalar(
                    select(func.count()).select_from(Task).where(Task.parent_task_id == task.id)
                )
                or 0
            )
            if children:
                raise field_error(
                    "parent_task_id", "a task with subtasks cannot become a subtask"
                )
            task.parent_task_id = parent.id

    if "assignee_ids" in data and data["assignee_ids"] is not None:
        new_ids = validate_assignees(session, workspace.id, data["assignee_ids"])
        current = set(assignee_ids_for(session, task.id))
        added = [user_id for user_id in new_ids if user_id not in current]
        for user_id in current:
            if user_id not in set(new_ids):
                session.execute(
                    delete(TaskAssignee).where(
                        TaskAssignee.task_id == task.id, TaskAssignee.user_id == user_id
                    )
                )
        for user_id in added:
            session.add(TaskAssignee(task_id=task.id, user_id=user_id, assigned_at=now))
        if added:
            notification_service.notify_users(
                session,
                added,
                type=NotificationType.TASK_ASSIGNED,
                title=f"You were assigned to {task.title}",
                body=f"{actor.display_name} assigned you to this task",
                task_id=task.id,
                project_id=project.id,
                exclude=actor.id,
            )

    task.is_overdue = compute_overdue(task, now)
    task.updated_at = now
    session.commit()
    publish(project.id, "task.updated", {"task_id": str(task.id)})
    return task


def delete_task(session: Session, task: Task, settings) -> None:
    subtask_ids = list(
        session.scalars(select(Task.id).where(Task.parent_task_id == task.id)).all()
    )
    task_ids = [task.id, *subtask_ids]
    storage_keys = list(
        session.scalars(
            select(TaskAttachment.storage_key).where(TaskAttachment.task_id.in_(task_ids))
        ).all()
    )
    session.delete(task)
    session.commit()
    delete_attachment_files(settings, storage_keys)


def add_dependency(session: Session, task: Task, depends_on_task_id: uuid.UUID) -> Task:
    if depends_on_task_id == task.id:
        raise field_error("depends_on_task_id", "a task cannot depend on itself")
    target = session.get(Task, depends_on_task_id)
    if target is None:
        raise field_error("depends_on_task_id", "task does not exist")
    if target.project_id != task.project_id:
        raise field_error("depends_on_task_id", "both tasks must belong to the same project")
    if task.id in dependency_closure(session, target.id):
        raise field_error("depends_on_task_id", "this dependency would create a cycle")
    existing = session.get(
        TaskDependency, {"task_id": task.id, "depends_on_task_id": depends_on_task_id}
    )
    if existing is None:
        session.add(
            TaskDependency(
                task_id=task.id,
                depends_on_task_id=depends_on_task_id,
                created_at=utcnow(),
            )
        )
        session.commit()
    return task


def remove_dependency(session: Session, task: Task, depends_on_task_id: uuid.UUID) -> Task:
    session.execute(
        delete(TaskDependency).where(
            TaskDependency.task_id == task.id,
            TaskDependency.depends_on_task_id == depends_on_task_id,
        )
    )
    session.commit()
    return task


def apply_status_change(
    session: Session,
    task: Task,
    project: Project,
    workspace: Workspace,
    actor: User,
    new_status: TaskStatus,
    note: str | None = None,
    now: datetime | None = None,
) -> Task:
    now = now or utcnow()
    from_status = task.status
    if from_status == new_status:
        return task

    session.add(
        TaskStatusChange(
            task_id=task.id,
            from_status=from_status,
            to_status=new_status,
            changed_by=actor.id,
            changed_at=now,
            note=note,
        )
    )
    task.status = new_status
    if new_status == TaskStatus.COMPLETED:
        task.completed_at = now
        task.completed_by = actor.id
    elif from_status == TaskStatus.COMPLETED:
        task.completed_at = None
        task.completed_by = None
    task.is_overdue = compute_overdue(task, now)
    task.updated_at = now

    if new_status == TaskStatus.UNDER_REVIEW:
        recipients = set(assignee_ids_for(session, task.id))
        recipients.update(workspace_manager_ids(session, workspace.id))
        notification_service.notify_users(
            session,
            recipients,
            type=NotificationType.REVIEW_REQUESTED,
            title=f"Review requested: {task.title}",
            body=f"{actor.display_name} moved the task to Under Review",
            task_id=task.id,
            project_id=project.id,
            exclude=actor.id,
        )
    return task


def change_status(
    session: Session,
    task: Task,
    project: Project,
    workspace: Workspace,
    actor: User,
    new_status: TaskStatus,
    note: str | None = None,
) -> Task:
    apply_status_change(session, task, project, workspace, actor, new_status, note)
    session.commit()
    publish(project.id, "task.status_changed", {"task_id": str(task.id)})
    return task


def assignees_for_tasks(session: Session, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
    grouped: dict[uuid.UUID, list[dict]] = defaultdict(list)
    if not task_ids:
        return grouped
    rows = session.execute(
        select(TaskAssignee.task_id, User.id, User.display_name)
        .join(User, User.id == TaskAssignee.user_id)
        .where(TaskAssignee.task_id.in_(task_ids))
        .order_by(User.display_name.asc(), User.id.asc())
    ).all()
    for task_id, user_id, display_name in rows:
        grouped[task_id].append({"id": str(user_id), "display_name": display_name})
    return grouped


def subtask_summary(task: Task, assignees: list[dict]) -> dict:
    return {
        "id": str(task.id),
        "title": task.title,
        "status": task.status,
        "priority": task.priority,
        "due_date": iso_utc(task.due_date),
        "is_overdue": task.is_overdue,
        "assignees": assignees,
    }


def serialize_task_detail(session: Session, task: Task) -> dict:
    assignees = assignees_for_tasks(session, [task.id]).get(task.id, [])

    subtasks = list(
        session.scalars(
            select(Task).where(Task.parent_task_id == task.id).order_by(Task.created_at.asc())
        ).all()
    )
    subtask_assignees = assignees_for_tasks(session, [subtask.id for subtask in subtasks])

    prerequisites = list(
        session.scalars(
            select(Task)
            .join(TaskDependency, TaskDependency.depends_on_task_id == Task.id)
            .where(TaskDependency.task_id == task.id)
            .order_by(Task.created_at.asc())
        ).all()
    )
    dependents = list(
        session.scalars(
            select(Task)
            .join(TaskDependency, TaskDependency.task_id == Task.id)
            .where(TaskDependency.depends_on_task_id == task.id)
            .order_by(Task.created_at.asc())
        ).all()
    )
    attachments = list(
        session.scalars(
            select(TaskAttachment)
            .where(TaskAttachment.task_id == task.id)
            .order_by(TaskAttachment.created_at.asc())
        ).all()
    )
    comment_count = (
        session.scalar(select(func.count()).select_from(Comment).where(Comment.task_id == task.id))
        or 0
    )
    blocker_count = (
        session.scalar(
            select(func.count())
            .select_from(Comment)
            .where(Comment.task_id == task.id, Comment.is_blocker.is_(True))
        )
        or 0
    )
    logged = (
        session.scalar(
            select(func.coalesce(func.sum(TimeEntry.hours), 0)).where(
                TimeEntry.task_id == task.id
            )
        )
        or 0
    )
    milestone_title = None
    if task.milestone_id is not None:
        milestone = session.get(Milestone, task.milestone_id)
        milestone_title = milestone.title if milestone is not None else None

    return {
        "id": str(task.id),
        "project_id": str(task.project_id),
        "milestone_id": str(task.milestone_id) if task.milestone_id else None,
        "milestone_title": milestone_title,
        "parent_task_id": str(task.parent_task_id) if task.parent_task_id else None,
        "title": task.title,
        "description": task.description,
        "status": task.status,
        "priority": task.priority,
        "estimate_hours": float(task.estimate_hours) if task.estimate_hours is not None else None,
        "logged_hours": float(logged),
        "start_date": iso_utc(task.start_date),
        "due_date": iso_utc(task.due_date),
        "completed_at": iso_utc(task.completed_at),
        "completed_by": str(task.completed_by) if task.completed_by else None,
        "is_overdue": task.is_overdue,
        "has_blocker": blocker_count > 0,
        "assignees": assignees,
        "subtasks": [
            subtask_summary(subtask, subtask_assignees.get(subtask.id, []))
            for subtask in subtasks
        ],
        "prerequisites": [
            {
                "id": str(item.id),
                "title": item.title,
                "status": item.status,
                "priority": item.priority,
            }
            for item in prerequisites
        ],
        "dependents": [
            {
                "id": str(item.id),
                "title": item.title,
                "status": item.status,
                "priority": item.priority,
            }
            for item in dependents
        ],
        "attachments": [serialize_attachment_summary(item) for item in attachments],
        "comment_count": comment_count,
        "created_by": str(task.created_by),
        "created_at": iso_utc(task.created_at),
        "updated_at": iso_utc(task.updated_at),
    }
