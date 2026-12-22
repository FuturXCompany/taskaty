"""Comment creation, mention notifications and blocker flagging."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import Comment, CommentMention, NotificationType, Project, Task, User
from ..schemas.comment import CommentCreate, CommentOut
from ..schemas.user import UserBrief
from . import notifications as notification_service
from .mentions import resolve_mentions


def create_comment(session: Session, task: Task, author: User, payload: CommentCreate) -> Comment:
    now = utcnow()
    comment = Comment(
        task_id=task.id,
        author_id=author.id,
        body=payload.body,
        is_blocker=payload.is_blocker,
        created_at=now,
        updated_at=now,
    )
    session.add(comment)
    session.flush()

    project = session.get(Project, task.project_id)
    for mentioned in resolve_mentions(session, project.workspace_id, author.id, payload.body):
        session.add(CommentMention(comment_id=comment.id, mentioned_user_id=mentioned.id))
        notification_service.create_notification(
            session,
            user_id=mentioned.id,
            type=NotificationType.MENTION.value,
            title=f"{author.display_name} mentioned you on {task.title}",
            body=payload.body[:500],
            task_id=task.id,
            project_id=task.project_id,
            created_at=now,
        )
    session.commit()
    return comment


def list_comments(session: Session, task_id: uuid.UUID, limit: int, offset: int) -> tuple[list[Comment], int]:
    base = select(Comment).where(Comment.task_id == task_id)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(
        session.scalars(
            base.order_by(Comment.created_at.asc(), Comment.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    return items, total


def serialize_comment(session: Session, comment: Comment) -> CommentOut:
    author = session.get(User, comment.author_id)
    mentions = session.execute(
        select(User.id, User.display_name)
        .join(CommentMention, CommentMention.mentioned_user_id == User.id)
        .where(CommentMention.comment_id == comment.id)
        .order_by(User.display_name.asc())
    ).all()
    return CommentOut(
        id=comment.id,
        task_id=comment.task_id,
        author=UserBrief(id=author.id, display_name=author.display_name),
        body=comment.body,
        is_blocker=comment.is_blocker,
        mentions=[UserBrief(id=row.id, display_name=row.display_name) for row in mentions],
        created_at=as_utc(comment.created_at),
    )
