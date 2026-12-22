"""@mention parsing and resolution against workspace members."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import User, WorkspaceMember

MENTION_PATTERN = re.compile(r"(?<![\w@])@([A-Za-z0-9._-]{2,64})")


def parse_handles(body: str) -> list[str]:
    """Return the distinct, lower-cased handles mentioned in ``body``."""
    return list(dict.fromkeys(handle.lower() for handle in MENTION_PATTERN.findall(body or "")))


def _member_keys(user: User) -> set[str]:
    local_part = user.email.split("@", 1)[0].lower()
    display_name = re.sub(r"\s+", "", user.display_name).lower()
    return {local_part, display_name}


def resolve_mentions(session: Session, workspace_id: uuid.UUID, author_id: uuid.UUID, body: str) -> list[User]:
    """Resolve every handle in ``body`` to the workspace members it matches.

    A handle matches a member when it equals, case-insensitively, the local part
    of the member's email or their display name with all whitespace removed. A
    handle that matches several members notifies all of them; a handle that
    matches nobody is ignored. The author is never matched.
    """
    handles = parse_handles(body)
    if not handles:
        return []
    members = list(
        session.scalars(
            select(User)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id, User.id != author_id)
        ).all()
    )
    matched: dict[uuid.UUID, User] = {}
    for member in members:
        keys = _member_keys(member)
        if any(handle in keys for handle in handles):
            matched[member.id] = member
    return sorted(matched.values(), key=lambda user: (user.display_name.lower(), str(user.id)))
