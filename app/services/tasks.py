"""Task CRUD, subtask nesting, dependency cycles, status transitions and serialisation."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import as_utc, utcnow
from ..errors import ApiError, field_error, validation_error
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
    TaskStatus,
    TaskStatusChange,
    TimeEntry,
    User,
    WorkspaceMember,
    WorkspaceRole,
)
from ..schemas.task import (
    AttachmentBrief,
    DependencyRef,
    SubtaskSummary,
    TaskCard,
    TaskCreate,
    TaskDetail,
    TaskUpdate,
)
from ..schemas.user import UserBrief
from . import notifications as notification_service
from .numbers import round_half_up, to_decimal

PRIORITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
STATUS_RANK = {"todo": 1, "in_progress": 2, "under_review": 3, "completed": 4}


def _dec(value: float | Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return round_half_up(to_decimal(value), 2)


def compute_is_overdue(due_date: datetime | None, status: str, now: datetime) -> bool:
    if due_date is None or status == TaskStatus.COMPLETED.value:
        return False
    return as_utc(due_date) < now


def validate_milestone(session: Session, project_id: uuid.UUID, milestone_id: uuid.UUID) -> Milestone:
    milestone = session.get(Milestone, milestone_id)
    if milestone is None or milestone.project_id != project_id:
        raise validation_error([field_error("milestone_id", "milestone does not belong to this project")])
    return milestone


def validate_assignees(session: Session, workspace_id: uuid.UUID, assignee_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if not assignee_ids:
        return []
    unique = list(dict.fromkeys(assignee_ids))
    member_ids = set(
        session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id.in_(unique),
            )
        ).all()
    )
    if any(user_id not in member_ids for user_id in unique):
        raise validation_error([field_error("assignee_ids", "all assignees must be members of the workspace")])
    return unique


def _validate_parent(session: Session, project_id: uuid.UUID, parent_task_id: uuid.UUID, task_id: uuid.UUID | None = None) -> Task:
    if task_id is not None and parent_task_id == task_id:
        raise validation_error([field_error("parent_task_id", "a task cannot be its own parent")])
    parent = session.get(Task, parent_task_id)
    if parent is None:
        raise validation_error([field_error("parent_task_id", "parent task does not exist")])
    if parent.project_id != project_id:
        raise validation_error([field_error("parent_task_id", "parent task must belong to the same project")])
    if parent.parent_task_id is not None:
        raise validation_error([field_error("parent_task_id", "subtasks cannot have subtasks")])
    return parent


def create_task(session: Session, project: Project, actor: User, payload: TaskCreate) -> Task:
    now = utcnow()
    milestone_id = payload.milestone_id
    if payload.parent_task_id is not None:
        parent = _validate_parent(session, project.id, payload.parent_task_id)
        if milestone_id is None:
            milestone_id = parent.milestone_id
    if milestone_id is not None:
        validate_milestone(session, project.id, milestone_id)
    assignees = validate_assignees(session, project.workspace_id, payload.assignee_ids)

    task = Task(
        project_id=project.id,
        milestone_id=milestone_id,
        parent_task_id=payload.parent_task_id,
        title=payload.title,
        description=payload.description,
        status=TaskStatus.TODO.value,
        priority=payload.priority.value,
        estimate_hours=_dec(payload.estimate_hours),
        start_date=as_utc(payload.start_date),
        due_date=as_utc(payload.due_date),
        is_overdue=compute_is_overdue(payload.due_date, TaskStatus.TODO.value, now),
        created_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    session.add(task)
    session.flush()
    for user_id in assignees:
        session.add(TaskAssignee(task_id=task.id, user_id=user_id, assigned_at=now))
    session.commit()
    return task


def update_task(session: Session, task: Task, payload: TaskUpdate) -> Task:
    now = utcnow()
    provided = payload.model_fields_set
    project = session.get(Project, task.project_id)

    if "title" in provided and payload.title is not None:
        task.title = payload.title
    if "description" in provided:
        task.description = payload.description
    if "priority" in provided and payload.priority is not None:
        task.priority = payload.priority.value
    if "estimate_hours" in provided:
        task.estimate_hours = _dec(payload.estimate_hours)
    if "start_date" in provided:
        task.start_date = as_utc(payload.start_date)
    if "due_date" in provided:
        task.due_date = as_utc(payload.due_date)
    if "milestone_id" in provided:
        if payload.milestone_id is None:
            task.milestone_id = None
        else:
            validate_milestone(session, task.project_id, payload.milestone_id)
            task.milestone_id = payload.milestone_id
    if "parent_task_id" in provided:
        if payload.parent_task_id is None:
            task.parent_task_id = None
        else:
            _validate_parent(session, task.project_id, payload.parent_task_id, task_id=task.id)
            has_subtasks = session.scalar(select(func.count(Task.id)).where(Task.parent_task_id == task.id)) or 0
            if has_subtasks:
                raise validation_error(
                    [field_error("parent_task_id", "a task with subtasks cannot become a subtask")]
                )
            task.parent_task_id = payload.parent_task_id
    if "assignee_ids" in provided and payload.assignee_ids is not None:
        assignees = validate_assignees(session, project.workspace_id, payload.assignee_ids)
        session.execute(delete(TaskAssignee).where(TaskAssignee.task_id == task.id))
        for user_id in assignees:
            session.add(TaskAssignee(task_id=task.id, user_id=user_id, assigned_at=now))

    task.is_overdue = compute_is_overdue(task.due_date, task.status, now)
    task.updated_at = now
    session.commit()
    return task


def delete_task(session: Session, task: Task, settings: Settings) -> None:
    """Delete a task, its subtasks and the stored attachment files."""
    task_ids = [task.id] + list(session.scalars(select(Task.id).where(Task.parent_task_id == task.id)).all())
    storage_keys = list(
        session.scalars(select(TaskAttachment.storage_key).where(TaskAttachment.task_id.in_(task_ids))).all()
    )
    session.delete(task)
    session.commit()
    base = Path(settings.attachment_dir)
    for key in storage_keys:
        try:
            (base / key).unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best effort cleanup
            pass


def _dependency_cycle_exists(session: Session, task_id: uuid.UUID, depends_on_task_id: uuid.UUID) -> bool:
    """Breadth-first walk from the proposed prerequisite looking for ``task_id``."""
    seen: set[uuid.UUID] = set()
    queue: list[uuid.UUID] = [depends_on_task_id]
    while queue:
        current = queue.pop(0)
        if current == task_id:
            return True
        if current in seen:
            continue
        seen.add(current)
        queue.extend(
            session.scalars(
                select(TaskDependency.depends_on_task_id).where(TaskDependency.task_id == current)
            ).all()
        )
    return False


def add_dependency(session: Session, task: Task, depends_on_task_id: uuid.UUID) -> Task:
    if depends_on_task_id == task.id:
        raise validation_error([field_error("depends_on_task_id", "a task cannot depend on itself")])
    prerequisite = session.get(Task, depends_on_task_id)
    if prerequisite is None:
        raise validation_error([field_error("depends_on_task_id", "prerequisite task does not exist")])
    if prerequisite.project_id != task.project_id:
        raise validation_error(
            [field_error("depends_on_task_id", "both tasks must belong to the same project")]
        )
    if _dependency_cycle_exists(session, task.id, depends_on_task_id):
        raise validation_error([field_error("depends_on_task_id", "this dependency would create a cycle")])
    existing = session.get(TaskDependency, {"task_id": task.id, "depends_on_task_id": depends_on_task_id})
    if existing is None:
        session.add(TaskDependency(task_id=task.id, depends_on_task_id=depends_on_task_id, created_at=utcnow()))
        session.commit()
    return task


def remove_dependency(session: Session, task: Task, depends_on_task_id: uuid.UUID) -> Task:
    existing = session.get(TaskDependency, {"task_id": task.id, "depends_on_task_id": depends_on_task_id})
    if existing is None:
        raise ApiError(404, "not_found", "Dependency not found")
    session.delete(existing)
    session.commit()
    return task


def _workspace_managers(session: Session, workspace_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role.in_([WorkspaceRole.OWNER.value, WorkspaceRole.MANAGER.value]),
            )
        ).all()
    )


def _task_assignee_ids(session: Session, task_id: uuid.UUID) -> set[uuid.UUID]:
    return set(session.scalars(select(TaskAssignee.user_id).where(TaskAssignee.task_id == task_id)).all())


def apply_status_change(
    session: Session,
    task: Task,
    actor: User,
    new_status: str,
    note: str | None,
    now: datetime,
) -> None:
    """Record a status transition, its audit row and its notifications."""
    previous = task.status
    task.status = new_status
    session.add(
        TaskStatusChange(
            task_id=task.id,
            from_status=previous,
            to_status=new_status,
            changed_by=actor.id,
            changed_at=now,
            note=note,
        )
    )
    if new_status == TaskStatus.COMPLETED.value:
        task.completed_at = now
        task.completed_by = actor.id
    elif previous == TaskStatus.COMPLETED.value:
        task.completed_at = None
        task.completed_by = None
    task.is_overdue = compute_is_overdue(task.due_date, new_status, now)
    task.updated_at = now

    if new_status == TaskStatus.UNDER_REVIEW.value:
        project = session.get(Project, task.project_id)
        recipients = (_task_assignee_ids(session, task.id) | _workspace_managers(session, project.workspace_id)) - {
            actor.id
        }
        for user_id in sorted(recipients, key=str):
            notification_service.create_notification(
                session,
                user_id=user_id,
                type=NotificationType.REVIEW_REQUESTED.value,
                title=f"Review requested: {task.title}",
                body=f"{actor.display_name} moved the task to Under Review",
                task_id=task.id,
                project_id=task.project_id,
                created_at=now,
            )


def change_status(session: Session, task: Task, actor: User, new_status: str, note: str | None) -> Task:
    now = utcnow()
    apply_status_change(session, task, actor, new_status, note, now)
    session.commit()
    return task


def approve_task(session: Session, task: Task, reviewer: User, note: str | None) -> Task:
    if task.status != TaskStatus.UNDER_REVIEW.value:
        raise ApiError(409, "conflict", "Only tasks under review can be approved")
    now = utcnow()
    session.add(
        TaskApproval(
            task_id=task.id,
            reviewer_id=reviewer.id,
            from_status=task.status,
            to_status=TaskStatus.COMPLETED.value,
            created_at=now,
        )
    )
    apply_status_change(session, task, reviewer, TaskStatus.COMPLETED.value, note or "Approved", now)
    recipients = (_task_assignee_ids(session, task.id) | {task.created_by}) - {reviewer.id}
    for user_id in sorted(recipients, key=str):
        notification_service.create_notification(
            session,
            user_id=user_id,
            type=NotificationType.APPROVAL_RECORDED.value,
            title=f"Approved: {task.title}",
            body=f"{reviewer.display_name} approved the task",
            task_id=task.id,
            project_id=task.project_id,
            created_at=now,
        )
    session.commit()
    return task


def _assignees_for_tasks(session: Session, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[UserBrief]]:
    result: dict[uuid.UUID, list[UserBrief]] = defaultdict(list)
    if not task_ids:
        return result
    rows = session.execute(
        select(TaskAssignee.task_id, User.id, User.display_name)
        .join(User, User.id == TaskAssignee.user_id)
        .where(TaskAssignee.task_id.in_(task_ids))
        .order_by(User.display_name.asc())
    ).all()
    for task_id, user_id, display_name in rows:
        result[task_id].append(UserBrief(id=user_id, display_name=display_name))
    return result


def _attachment_brief(attachment: TaskAttachment) -> AttachmentBrief:
    return AttachmentBrief(
        id=attachment.id,
        filename=attachment.filename,
        content_type=attachment.content_type,
        size_bytes=attachment.size_bytes,
        created_at=as_utc(attachment.created_at),
    )


def _subtask_summary(task: Task, assignees: list[UserBrief]) -> SubtaskSummary:
    return SubtaskSummary(
        id=task.id,
        title=task.title,
        status=task.status,
        priority=task.priority,
        due_date=as_utc(task.due_date),
        is_overdue=task.is_overdue,
        assignees=assignees,
    )


def build_task_cards(session: Session, tasks: list[Task]) -> list[TaskCard]:
    """Build the shared ``TaskCard`` projection for a list of tasks."""
    if not tasks:
        return []
    task_ids = [task.id for task in tasks]
    assignees = _assignees_for_tasks(session, task_ids)

    subtasks = list(
        session.scalars(select(Task).where(Task.parent_task_id.in_(task_ids)).order_by(Task.created_at.asc())).all()
    )
    subtask_assignees = _assignees_for_tasks(session, [sub.id for sub in subtasks])
    subtasks_by_parent: dict[uuid.UUID, list[SubtaskSummary]] = defaultdict(list)
    for sub in subtasks:
        subtasks_by_parent[sub.parent_task_id].append(_subtask_summary(sub, subtask_assignees.get(sub.id, [])))

    attachments = list(
        session.scalars(
            select(TaskAttachment).where(TaskAttachment.task_id.in_(task_ids)).order_by(TaskAttachment.created_at.asc())
        ).all()
    )
    attachments_by_task: dict[uuid.UUID, list[AttachmentBrief]] = defaultdict(list)
    for attachment in attachments:
        attachments_by_task[attachment.task_id].append(_attachment_brief(attachment))

    logged_rows = session.execute(
        select(TimeEntry.task_id, func.coalesce(func.sum(TimeEntry.hours), 0))
        .where(TimeEntry.task_id.in_(task_ids))
        .group_by(TimeEntry.task_id)
    ).all()
    logged_by_task = {task_id: round_half_up(to_decimal(hours), 2) for task_id, hours in logged_rows}

    comment_rows = session.execute(
        select(Comment.task_id, func.count(Comment.id)).where(Comment.task_id.in_(task_ids)).group_by(Comment.task_id)
    ).all()
    comments_by_task = {task_id: count for task_id, count in comment_rows}

    blocker_ids = set(
        session.scalars(
            select(Comment.task_id).where(Comment.task_id.in_(task_ids), Comment.is_blocker.is_(True))
        ).all()
    )

    milestone_ids = {task.milestone_id for task in tasks if task.milestone_id is not None}
    milestone_titles: dict[uuid.UUID, str] = {}
    if milestone_ids:
        milestone_titles = dict(
            session.execute(select(Milestone.id, Milestone.title).where(Milestone.id.in_(milestone_ids))).all()
        )

    cards: list[TaskCard] = []
    for task in tasks:
        task_subtasks = subtasks_by_parent.get(task.id, [])
        task_attachments = attachments_by_task.get(task.id, [])
        start_date = as_utc(task.start_date)
        if start_date is None:
            created = as_utc(task.created_at)
            start_date = created.replace(hour=0, minute=0, second=0, microsecond=0)
        cards.append(
            TaskCard(
                id=task.id,
                project_id=task.project_id,
                title=task.title,
                status=task.status,
                priority=task.priority,
                start_date=start_date,
                due_date=as_utc(task.due_date),
                is_overdue=task.is_overdue,
                assignees=assignees.get(task.id, []),
                milestone_id=task.milestone_id,
                milestone_title=milestone_titles.get(task.milestone_id) if task.milestone_id else None,
                estimate_hours=float(task.estimate_hours) if task.estimate_hours is not None else None,
                logged_hours=float(logged_by_task.get(task.id, Decimal("0"))),
                subtask_count=len(task_subtasks),
                completed_subtask_count=sum(1 for sub in task_subtasks if sub.status == TaskStatus.COMPLETED.value),
                subtasks=task_subtasks,
                attachment_count=len(task_attachments),
                attachments=task_attachments,
                comment_count=comments_by_task.get(task.id, 0),
                has_blocker=task.id in blocker_ids,
            )
        )
    return cards


def serialize_task_detail(session: Session, task: Task) -> TaskDetail:
    assignees = _assignees_for_tasks(session, [task.id]).get(task.id, [])
    subtasks = list(
        session.scalars(select(Task).where(Task.parent_task_id == task.id).order_by(Task.created_at.asc())).all()
    )
    subtask_assignees = _assignees_for_tasks(session, [sub.id for sub in subtasks])
    prerequisites = session.execute(
        select(Task.id, Task.title, Task.status, Task.priority)
        .join(TaskDependency, TaskDependency.depends_on_task_id == Task.id)
        .where(TaskDependency.task_id == task.id)
        .order_by(Task.created_at.asc())
    ).all()
    dependents = session.execute(
        select(Task.id, Task.title, Task.status, Task.priority)
        .join(TaskDependency, TaskDependency.task_id == Task.id)
        .where(TaskDependency.depends_on_task_id == task.id)
        .order_by(Task.created_at.asc())
    ).all()
    attachments = list(
        session.scalars(
            select(TaskAttachment).where(TaskAttachment.task_id == task.id).order_by(TaskAttachment.created_at.asc())
        ).all()
    )
    logged = session.scalar(select(func.coalesce(func.sum(TimeEntry.hours), 0)).where(TimeEntry.task_id == task.id))
    comment_count = session.scalar(select(func.count(Comment.id)).where(Comment.task_id == task.id)) or 0
    blocker_count = (
        session.scalar(
            select(func.count(Comment.id)).where(Comment.task_id == task.id, Comment.is_blocker.is_(True))
        )
        or 0
    )
    milestone_title = None
    if task.milestone_id is not None:
        milestone_title = session.scalar(select(Milestone.title).where(Milestone.id == task.milestone_id))

    return TaskDetail(
        id=task.id,
        project_id=task.project_id,
        milestone_id=task.milestone_id,
        milestone_title=milestone_title,
        parent_task_id=task.parent_task_id,
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        estimate_hours=float(task.estimate_hours) if task.estimate_hours is not None else None,
        logged_hours=float(round_half_up(to_decimal(logged), 2)),
        start_date=as_utc(task.start_date),
        due_date=as_utc(task.due_date),
        completed_at=as_utc(task.completed_at),
        completed_by=task.completed_by,
        is_overdue=task.is_overdue,
        has_blocker=blocker_count > 0,
        assignees=assignees,
        subtasks=[_subtask_summary(sub, subtask_assignees.get(sub.id, [])) for sub in subtasks],
        prerequisites=[
            DependencyRef(id=row.id, title=row.title, status=row.status, priority=row.priority) for row in prerequisites
        ],
        dependents=[
            DependencyRef(id=row.id, title=row.title, status=row.status, priority=row.priority) for row in dependents
        ],
        attachments=[_attachment_brief(attachment) for attachment in attachments],
        comment_count=comment_count,
        created_by=task.created_by,
        created_at=as_utc(task.created_at),
        updated_at=as_utc(task.updated_at),
    )
