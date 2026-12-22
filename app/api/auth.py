"""Registration, sign-in and the authenticated profile endpoint."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..errors import ApiError
from ..models import GlobalRole, User
from ..schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from ..schemas.user import UserOut
from ..security import create_access_token, get_current_user, hash_password, verify_password
from ..services.users import DEFAULT_CAPACITY, serialize_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", status_code=201, response_model=TokenResponse)
def register(payload: RegisterRequest, request: Request, session: Session = Depends(get_db)) -> TokenResponse:
    existing = session.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise ApiError(409, "conflict", "An account with that email address already exists")
    now = utcnow()
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        role=GlobalRole.MEMBER.value,
        weekly_capacity_hours=DEFAULT_CAPACITY,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    session.add(user)
    session.commit()
    token, expires_in = create_access_token(user.id, request.app.state.settings)
    return TokenResponse(access_token=token, token_type="bearer", expires_in=expires_in, user=serialize_user(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, session: Session = Depends(get_db)) -> TokenResponse:
    user = session.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, "unauthorized", "Invalid email or password")
    if not user.is_active:
        raise ApiError(401, "unauthorized", "Account is not active")
    token, expires_in = create_access_token(user.id, request.app.state.settings)
    return TokenResponse(access_token=token, token_type="bearer", expires_in=expires_in, user=serialize_user(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return serialize_user(user)
