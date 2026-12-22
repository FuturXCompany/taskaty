from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import User, WorkspaceMember

MENTION_PATTERN = re.compile(r"(?<![\w@])@([A-Za-z0-9._-]{2,64})")


def extract_handles(body: str) -> list[str]:
    return MENTION_PATTERN.findall(body or "")


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value or "").lower()


def resolve_mentions(
    session: Session,
    workspace_id: uuid.UUID,
    body: str,
    author_id: uuid.UUID,
) -> list[User]:
    """Resolve every handle against the workspace's members, excluding the author.

    A handle matches a member when it equals, case-insensitively, the local part of
    their email address or their display name with all whitespace removed. Unknown
    handles are ignored; a handle that matches several members notifies all of them.
    """
    handles = {handle.lower() for handle in extract_handles(body)}
    if not handles:
        return []
    members = list(
        session.scalars(
            select(User)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(User.display_name.asc(), User.id.asc())
        ).all()
    )
    matched: dict[uuid.UUID, User] = {}
    for member in members:
        if member.id == author_id:
            continue
        local_part = member.email.split("@")[0].lower()
        if local_part in handles or _compact(member.display_name) in handles:
            matched[member.id] = member
    return list(matched.values())
