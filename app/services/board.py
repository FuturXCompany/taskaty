"""Board grouping and the list/timeline projections."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import Task, TaskAssignee, TaskStatus
from ..schemas.task import Board, BoardColumn, TaskCard
from .tasks import PRIORITY_RANK, STATUS_RANK, build_task_cards

COLUMN_TITLES = [
    (TaskStatus.TODO.value, "To Do"),
    (TaskStatus.IN_PROGRESS.value, "In Progress"),
    (TaskStatus.UNDER_REVIEW.value, "Under Review"),
    (TaskStatus.COMPLETED.value, "Completed"),
]

_MAX_DATETIME = datetime.max.replace(tzinfo=timezone.utc)


def _card_sort_key(task: Task):
    due = as_utc(task.due_date)
    return (
        due is None,
        due or _MAX_DATETIME,
        -PRIORITY_RANK.get(task.priority, 0),
        as_utc(task.created_at),
    )


def _base_query(project_id: uuid.UUID, milestone_id, assignee_id):
    stmt = select(Task).where(Task.project_id == project_id, Task.parent_task_id.is_(None))
    if milestone_id is not None:
        stmt = stmt.where(Task.milestone_id == milestone_id)
    if assignee_id is not None:
        stmt = stmt.where(
            Task.id.in_(select(TaskAssignee.task_id).where(TaskAssignee.user_id == assignee_id))
        )
    return stmt


def build_board(
    session: Session,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
) -> Board:
    tasks = list(session.scalars(_base_query(project_id, milestone_id, assignee_id)).all())
    tasks.sort(key=_card_sort_key)
    cards = build_task_cards(session, tasks)
    by_status: dict[str, list[TaskCard]] = defaultdict(list)
    for card in cards:
        by_status[card.status].append(card)
    columns = [
        BoardColumn(status=status, title=title, count=len(by_status.get(status, [])), tasks=by_status.get(status, []))
        for status, title in COLUMN_TITLES
    ]
    return Board(project_id=project_id, generated_at=utcnow(), columns=columns)


def _order_clauses(sort: str, order: str):
    if sort == "due_date":
        if order == "asc":
            return [case((Task.due_date.is_(None), 1), else_=0), Task.due_date.asc()]
        return [case((Task.due_date.is_(None), 0), else_=1), Task.due_date.desc()]
    if sort == "priority":
        expr = case(PRIORITY_RANK, value=Task.priority, else_=0)
        return [expr.asc() if order == "asc" else expr.desc()]
    if sort == "status":
        expr = case(STATUS_RANK, value=Task.status, else_=0)
        return [expr.asc() if order == "asc" else expr.desc()]
    return [Task.created_at.asc() if order == "asc" else Task.created_at.desc()]


def list_task_cards(
    session: Session,
    project_id: uuid.UUID,
    *,
    sort: str,
    order: str,
    status: str | None,
    priority: str | None,
    assignee_id: uuid.UUID | None,
    milestone_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[TaskCard], int]:
    base = _base_query(project_id, milestone_id, assignee_id)
    if status is not None:
        base = base.where(Task.status == status)
    if priority is not None:
        base = base.where(Task.priority == priority)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    stmt = base.order_by(*_order_clauses(sort, order), Task.id.asc()).limit(limit).offset(offset)
    tasks = list(session.scalars(stmt).all())
    return build_task_cards(session, tasks), total
