from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import GlobalRole, User
from ..models.base import utcnow
from ..schemas.common import Page
from ..schemas.user import UserOut, UserRoleUpdateRequest, UserUpdateMeRequest, UserUpdateRequest
from ..security import get_current_user
from ..services.rbac import parse_uuid, require_global_role
from ..services.users import (
    serialize_user,
    validate_display_name,
    validate_weekly_capacity,
)

router = APIRouter(prefix="/api/users", tags=["users"])


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdateMeRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    data = payload.model_dump(exclude_unset=True)
    if data.get("display_name") is not None:
        user.display_name = validate_display_name(data["display_name"])
    if data.get("weekly_capacity_hours") is not None:
        user.weekly_capacity_hours = validate_weekly_capacity(data["weekly_capacity_hours"])
    user.updated_at = utcnow()
    session.commit()
    return serialize_user(user)


@router.get("", response_model=Page[UserOut])
def list_users(
    role: GlobalRole | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    require_global_role(user, GlobalRole.ADMIN)
    statement = select(User)
    if role is not None:
        statement = statement.where(User.role == role)
    if q:
        needle = f"%{q.strip().lower()}%"
        statement = statement.where(
            or_(func.lower(User.email).like(needle), func.lower(User.display_name).like(needle))
        )
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    users = list(
        session.scalars(
            statement.order_by(User.created_at.asc(), User.id.asc()).limit(limit).offset(offset)
        ).all()
    )
    return {
        "items": [serialize_user(item) for item in users],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    require_global_role(user, GlobalRole.ADMIN)
    target = session.get(User, parse_uuid(user_id, "User"))
    if target is None:
        raise ApiError(404, "not_found", "User not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("display_name") is not None:
        target.display_name = validate_display_name(data["display_name"])
    if data.get("weekly_capacity_hours") is not None:
        target.weekly_capacity_hours = validate_weekly_capacity(data["weekly_capacity_hours"])
    if data.get("is_active") is not None:
        target.is_active = bool(data["is_active"])
    target.updated_at = utcnow()
    session.commit()
    return serialize_user(target)


@router.patch("/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: str,
    payload: UserRoleUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    require_global_role(user, GlobalRole.ADMIN)
    target = session.get(User, parse_uuid(user_id, "User"))
    if target is None:
        raise ApiError(404, "not_found", "User not found")
    target.role = payload.role
    target.updated_at = utcnow()
    session.commit()
    return serialize_user(target)
