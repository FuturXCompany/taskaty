"""User serialisation and account updates."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import User
from ..schemas.user import UserOut
from .numbers import round_half_up, to_decimal


def serialize_user(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        weekly_capacity_hours=float(user.weekly_capacity_hours),
        is_active=user.is_active,
        created_at=as_utc(user.created_at),
    )


def list_users(
    session: Session, role: str | None, query: str | None, limit: int, offset: int
) -> tuple[list[User], int]:
    base = select(User)
    if role is not None:
        base = base.where(User.role == role)
    if query:
        pattern = f"%{query.lower()}%"
        base = base.where(or_(func.lower(User.email).like(pattern), func.lower(User.display_name).like(pattern)))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = list(session.scalars(base.order_by(User.created_at.asc(), User.id.asc()).limit(limit).offset(offset)).all())
    return items, total


def apply_user_update(
    session: Session,
    user: User,
    *,
    display_name: str | None = None,
    weekly_capacity_hours: float | None = None,
    is_active: bool | None = None,
) -> User:
    if display_name is not None:
        user.display_name = display_name
    if weekly_capacity_hours is not None:
        user.weekly_capacity_hours = round_half_up(to_decimal(weekly_capacity_hours), 2)
    if is_active is not None:
        user.is_active = is_active
    user.updated_at = utcnow()
    session.commit()
    return user


DEFAULT_CAPACITY = Decimal("40.00")
