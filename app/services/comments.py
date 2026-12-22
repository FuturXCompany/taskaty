from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import (
    Comment,
    CommentMention,
    NotificationType,
    Project,
    Task,
    TaskApproval,
    TaskStatus,
    User,
    Workspace,
)
from ..models.base import iso_utc, utcnow
from . import notifications as notification_service
from .events import publish
from .mentions import resolve_mentions
from .tasks import apply_status_change, assignee_ids_for

MAX_COMMENT_LENGTH = 5000


def _body_error(message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": "body", "message": message}],
    )


def serialize_comment(session: Session, comment: Comment) -> dict:
    author = session.get(User, comment.author_id)
    mentions = list(
        session.scalars(
            select(User)
            .join(CommentMention, CommentMention.mentioned_user_id == User.id)
            .where(CommentMention.comment_id == comment.id)
            .order_by(User.display_name.asc(), User.id.asc())
        ).all()
    )
    return {
        "id": str(comment.id),
        "task_id": str(comment.task_id),
        "author": {
            "id": str(comment.author_id),
            "display_name": author.display_name if author is not None else "Unknown",
        },
        "body": comment.body,
        "is_blocker": comment.is_blocker,
        "mentions": [
            {"id": str(user.id), "display_name": user.display_name} for user in mentions
        ],
        "created_at": iso_utc(comment.created_at),
    }


def create_comment(
    session: Session,
    task: Task,
    project: Project,
    workspace: Workspace,
    actor: User,
    *,
    body: str,
    is_blocker: bool,
) -> Comment:
    text = (body or "").strip()
    if not text:
        raise _body_error("must not be empty")
    if len(text) > MAX_COMMENT_LENGTH:
        raise _body_error(f"must be at most {MAX_COMMENT_LENGTH} characters")

    now = utcnow()
    comment = Comment(
        task_id=task.id,
        author_id=actor.id,
        body=text,
        is_blocker=bool(is_blocker),
        created_at=now,
        updated_at=now,
    )
    session.add(comment)
    session.flush()

    mentioned = resolve_mentions(session, workspace.id, text, actor.id)
    for user in mentioned:
        session.add(CommentMention(comment_id=comment.id, mentioned_user_id=user.id))
    for user in mentioned:
        notification_service.create_notification(
            session,
            user_id=user.id,
            type=NotificationType.MENTION,
            title=f"{actor.display_name} mentioned you on {task.title}",
            body=text[:500],
            task_id=task.id,
            project_id=project.id,
        )
    session.commit()
    publish(project.id, "comment.created", {"task_id": str(task.id), "comment_id": str(comment.id)})
    return comment


def list_comments(
    session: Session, task: Task, *, limit: int, offset: int
) -> tuple[list[Comment], int]:
    base = select(Comment).where(Comment.task_id == task.id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(Comment.created_at.asc(), Comment.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    return items, total


def approve_task(
    session: Session,
    task: Task,
    project: Project,
    workspace: Workspace,
    actor: User,
    note: str | None = None,
) -> Task:
    if task.status != TaskStatus.UNDER_REVIEW:
        raise ApiError(409, "conflict", "Only a task in under_review can be approved")

    now = utcnow()
    session.add(
        TaskApproval(
            task_id=task.id,
            reviewer_id=actor.id,
            from_status=TaskStatus.UNDER_REVIEW,
            to_status=TaskStatus.COMPLETED,
            created_at=now,
        )
    )
    apply_status_change(
        session, task, project, workspace, actor, TaskStatus.COMPLETED, note, now=now
    )

    recipients = set(assignee_ids_for(session, task.id))
    recipients.add(task.created_by)
    notification_service.notify_users(
        session,
        recipients,
        type=NotificationType.APPROVAL_RECORDED,
        title=f"Approved: {task.title}",
        body=f"{actor.display_name} approved this task",
        task_id=task.id,
        project_id=project.id,
        exclude=actor.id,
    )
    session.commit()
    publish(project.id, "task.status_changed", {"task_id": str(task.id)})
    return task
