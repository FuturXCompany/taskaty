"""Account management endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import GlobalRole, User
from ..schemas.common import Page
from ..schemas.user import UserAdminUpdate, UserMeUpdate, UserOut, UserRoleUpdate
from ..security import get_current_user, require_global_role
from ..services.users import apply_user_update, list_users, serialize_user

router = APIRouter(prefix="/api/users", tags=["users"])


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserMeUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> UserOut:
    updated = apply_user_update(
        session,
        user,
        display_name=payload.display_name if "display_name" in payload.model_fields_set else None,
        weekly_capacity_hours=(
            payload.weekly_capacity_hours if "weekly_capacity_hours" in payload.model_fields_set else None
        ),
    )
    return serialize_user(updated)


@router.get("", response_model=Page[UserOut])
def list_all_users(
    role: GlobalRole | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _admin: User = Depends(require_global_role(GlobalRole.ADMIN.value)),
    session: Session = Depends(get_db),
) -> Page[UserOut]:
    items, total = list_users(session, role.value if role else None, q, limit, offset)
    return Page[UserOut](items=[serialize_user(user) for user in items], total=total, limit=limit, offset=offset)


@router.patch("/{user_id}", response_model=UserOut)
def admin_update_user(
    user_id: uuid.UUID,
    payload: UserAdminUpdate,
    _admin: User = Depends(require_global_role(GlobalRole.ADMIN.value)),
    session: Session = Depends(get_db),
) -> UserOut:
    target = session.get(User, user_id)
    if target is None:
        raise ApiError(404, "not_found", "User not found")
    provided = payload.model_fields_set
    updated = apply_user_update(
        session,
        target,
        display_name=payload.display_name if "display_name" in provided else None,
        weekly_capacity_hours=payload.weekly_capacity_hours if "weekly_capacity_hours" in provided else None,
        is_active=payload.is_active if "is_active" in provided else None,
    )
    return serialize_user(updated)


@router.patch("/{user_id}/role", response_model=UserOut)
def change_user_role(
    user_id: uuid.UUID,
    payload: UserRoleUpdate,
    _admin: User = Depends(require_global_role(GlobalRole.ADMIN.value)),
    session: Session = Depends(get_db),
) -> UserOut:
    target = session.get(User, user_id)
    if target is None:
        raise ApiError(404, "not_found", "User not found")
    target.role = payload.role.value
    session.commit()
    return serialize_user(target)
