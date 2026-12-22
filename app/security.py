"""Password hashing, JWT bearer tokens and the authenticated-user dependency."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .config import Settings
from .db import get_db
from .errors import ApiError
from .models.user import User

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a password with Argon2id and a per-password salt."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: uuid.UUID, settings: Settings, now: datetime | None = None) -> tuple[str, int]:
    """Return ``(token, expires_in_seconds)`` for ``user_id``."""
    issued_at = now or datetime.now(timezone.utc)
    expires_in = settings.access_token_ttl_minutes * 60
    payload = {
        "sub": str(user_id),
        "iat": int(issued_at.timestamp()),
        "exp": int((issued_at + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, settings.resolved_secret_key(), algorithm="HS256")
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> dict:
    try:
        return jwt.decode(token, settings.resolved_secret_key(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ApiError(401, "unauthorized", "Invalid or expired access token") from exc


def _bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization") or ""
    if not header.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "Missing or invalid Authorization header")
    token = header.split(" ", 1)[1].strip()
    if not token:
        raise ApiError(401, "unauthorized", "Missing or invalid Authorization header")
    return token


def get_current_user(request: Request, session: Session = Depends(get_db)) -> User:
    """Resolve the caller from the bearer token, or raise ``401``."""
    settings: Settings = request.app.state.settings
    payload = decode_access_token(_bearer_token(request), settings)
    subject = payload.get("sub")
    try:
        user_id = uuid.UUID(str(subject))
    except (ValueError, TypeError) as exc:
        raise ApiError(401, "unauthorized", "Invalid or expired access token") from exc
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise ApiError(401, "unauthorized", "Account is not active")
    return user


def require_global_role(*roles: str):
    """Dependency factory enforcing a global account role."""

    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", "This action requires a different account role")
        return user

    return _dependency
