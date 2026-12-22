from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .db import get_db
from .errors import ApiError
from .models.user import User

_hasher = PasswordHasher()


def configure_password_hasher(env: str) -> None:
    """Use cheaper Argon2 parameters under test so the suite stays fast."""
    global _hasher
    if env == "test":
        _hasher = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1, hash_len=16, salt_len=8)
    else:
        _hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def create_access_token(user_id: uuid.UUID, settings) -> tuple[str, int]:
    expires_in = int(settings.access_token_ttl_minutes) * 60
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, settings.taskaty_secret_key, algorithm="HS256")
    return token, expires_in


def decode_access_token(token: str, settings) -> uuid.UUID:
    try:
        payload = jwt.decode(token, settings.taskaty_secret_key, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ApiError(401, "unauthorized", "Invalid or expired access token") from exc
    subject = payload.get("sub")
    if not subject:
        raise ApiError(401, "unauthorized", "Invalid or expired access token")
    try:
        return uuid.UUID(str(subject))
    except ValueError as exc:
        raise ApiError(401, "unauthorized", "Invalid or expired access token") from exc


def get_current_user(request: Request, session: Session = Depends(get_db)) -> User:
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "Authentication required")
    token = header[7:].strip()
    if not token:
        raise ApiError(401, "unauthorized", "Authentication required")
    settings = request.app.state.settings
    user_id = decode_access_token(token, settings)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise ApiError(401, "unauthorized", "Authentication required")
    return user
