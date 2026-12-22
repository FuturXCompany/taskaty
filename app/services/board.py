from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models import (
    Comment,
    Milestone,
    Project,
    Task,
    TaskAssignee,
    TaskAttachment,
    TaskPriority,
    TaskStatus,
    TimeEntry,
)
from ..models.base import as_utc, iso_utc, utcnow
from .attachments import serialize_attachment_summary
from .tasks import assignees_for_tasks, subtask_summary

COLUMN_TITLES: list[tuple[TaskStatus, str]] = [
    (TaskStatus.TODO, "To Do"),
    (TaskStatus.IN_PROGRESS, "In Progress"),
    (TaskStatus.UNDER_REVIEW, "Under Review"),
    (TaskStatus.COMPLETED, "Completed"),
]

PRIORITY_RANK: dict[TaskPriority, int] = {
    TaskPriority.LOW: 1,
    TaskPriority.MEDIUM: 2,
    TaskPriority.HIGH: 3,
    TaskPriority.CRITICAL: 4,
}

STATUS_RANK: dict[TaskStatus, int] = {
    TaskStatus.TODO: 1,
    TaskStatus.IN_PROGRESS: 2,
    TaskStatus.UNDER_REVIEW: 3,
    TaskStatus.COMPLETED: 4,
}


def priority_expression():
    return case(PRIORITY_RANK, value=Task.priority, else_=0)


def status_expression():
    return case(STATUS_RANK, value=Task.status, else_=0)


def card_start_date(task: Task) -> str:
    if task.start_date is not None:
        return iso_utc(task.start_date)
    created = as_utc(task.created_at)
    assert created is not None
    return iso_utc(created.replace(hour=0, minute=0, second=0, microsecond=0))


def serialize_cards(session: Session, tasks: list[Task]) -> list[dict]:
    if not tasks:
        return []
    task_ids = [task.id for task in tasks]
    assignees = assignees_for_tasks(session, task_ids)

    subtasks = list(
        session.scalars(
            select(Task).where(Task.parent_task_id.in_(task_ids)).order_by(Task.created_at.asc())
        ).all()
    )
    subtasks_by_parent: dict[uuid.UUID, list[Task]] = defaultdict(list)
    for subtask in subtasks:
        subtasks_by_parent[subtask.parent_task_id].append(subtask)
    subtask_assignees = assignees_for_tasks(session, [subtask.id for subtask in subtasks])

    attachments = list(
        session.scalars(
            select(TaskAttachment)
            .where(TaskAttachment.task_id.in_(task_ids))
            .order_by(TaskAttachment.created_at.asc())
        ).all()
    )
    attachments_by_task: dict[uuid.UUID, list[TaskAttachment]] = defaultdict(list)
    for attachment in attachments:
        attachments_by_task[attachment.task_id].append(attachment)

    comment_counts = dict(
        session.execute(
            select(Comment.task_id, func.count())
            .where(Comment.task_id.in_(task_ids))
            .group_by(Comment.task_id)
        ).all()
    )
    blocker_task_ids = set(
        session.scalars(
            select(Comment.task_id)
            .where(Comment.task_id.in_(task_ids), Comment.is_blocker.is_(True))
            .distinct()
        ).all()
    )
    logged_hours = dict(
        session.execute(
            select(TimeEntry.task_id, func.sum(TimeEntry.hours))
            .where(TimeEntry.task_id.in_(task_ids))
            .group_by(TimeEntry.task_id)
        ).all()
    )
    milestone_ids = {task.milestone_id for task in tasks if task.milestone_id is not None}
    milestone_titles: dict[uuid.UUID, str] = {}
    if milestone_ids:
        milestone_titles = dict(
            session.execute(
                select(Milestone.id, Milestone.title).where(Milestone.id.in_(milestone_ids))
            ).all()
        )

    cards: list[dict] = []
    for task in tasks:
        task_subtasks = subtasks_by_parent.get(task.id, [])
        task_attachments = attachments_by_task.get(task.id, [])
        cards.append(
            {
                "id": str(task.id),
                "project_id": str(task.project_id),
                "title": task.title,
                "status": task.status,
                "priority": task.priority,
                "start_date": card_start_date(task),
                "due_date": iso_utc(task.due_date),
                "is_overdue": task.is_overdue,
                "assignees": assignees.get(task.id, []),
                "milestone_id": str(task.milestone_id) if task.milestone_id else None,
                "milestone_title": milestone_titles.get(task.milestone_id)
                if task.milestone_id
                else None,
                "estimate_hours": float(task.estimate_hours)
                if task.estimate_hours is not None
                else None,
                "logged_hours": float(logged_hours.get(task.id) or 0),
                "subtask_count": len(task_subtasks),
                "completed_subtask_count": sum(
                    1 for subtask in task_subtasks if subtask.status == TaskStatus.COMPLETED
                ),
                "subtasks": [
                    subtask_summary(subtask, subtask_assignees.get(subtask.id, []))
                    for subtask in task_subtasks
                ],
                "attachment_count": len(task_attachments),
                "attachments": [
                    serialize_attachment_summary(attachment) for attachment in task_attachments
                ],
                "comment_count": int(comment_counts.get(task.id) or 0),
                "has_blocker": task.id in blocker_task_ids,
            }
        )
    return cards


def _top_level_query(project_id: uuid.UUID):
    return select(Task).where(Task.project_id == project_id, Task.parent_task_id.is_(None))


def build_board(
    session: Session,
    project: Project,
    *,
    milestone_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> dict:
    now = now or utcnow()
    statement = _top_level_query(project.id)
    if milestone_id is not None:
        statement = statement.where(Task.milestone_id == milestone_id)
    if assignee_id is not None:
        statement = statement.where(
            Task.id.in_(
                select(TaskAssignee.task_id).where(TaskAssignee.user_id == assignee_id)
            )
        )
    statement = statement.order_by(
        case((Task.due_date.is_(None), 1), else_=0),
        Task.due_date.asc(),
        priority_expression().desc(),
        Task.created_at.asc(),
    )
    tasks = list(session.scalars(statement).all())
    cards = serialize_cards(session, tasks)
    grouped: dict[TaskStatus, list[dict]] = defaultdict(list)
    for card in cards:
        grouped[card["status"]].append(card)
    columns = [
        {
            "status": status,
            "title": title,
            "count": len(grouped.get(status, [])),
            "tasks": grouped.get(status, []),
        }
        for status, title in COLUMN_TITLES
    ]
    return {
        "project_id": str(project.id),
        "generated_at": iso_utc(now),
        "columns": columns,
    }


def order_clauses(sort: str, order: str) -> list:
    descending = order == "desc"
    if sort == "due_date":
        null_rank = case((Task.due_date.is_(None), 0 if descending else 1), else_=1 if descending else 0)
        due = Task.due_date.desc() if descending else Task.due_date.asc()
        return [null_rank, due, Task.created_at.asc()]
    if sort == "priority":
        expression = priority_expression()
        return [expression.desc() if descending else expression.asc(), Task.created_at.asc()]
    if sort == "status":
        expression = status_expression()
        return [expression.desc() if descending else expression.asc(), Task.created_at.asc()]
    return [Task.created_at.desc() if descending else Task.created_at.asc()]


def list_cards(
    session: Session,
    project: Project,
    *,
    sort: str,
    order: str,
    status: TaskStatus | None = None,
    priority: TaskPriority | None = None,
    assignee_id: uuid.UUID | None = None,
    milestone_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    statement = _top_level_query(project.id)
    if status is not None:
        statement = statement.where(Task.status == status)
    if priority is not None:
        statement = statement.where(Task.priority == priority)
    if milestone_id is not None:
        statement = statement.where(Task.milestone_id == milestone_id)
    if assignee_id is not None:
        statement = statement.where(
            Task.id.in_(
                select(TaskAssignee.task_id).where(TaskAssignee.user_id == assignee_id)
            )
        )
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    tasks = list(
        session.scalars(statement.order_by(*order_clauses(sort, order)).limit(limit).offset(offset)).all()
    )
    return serialize_cards(session, tasks), total
