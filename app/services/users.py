from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import GlobalRole, User
from ..models.base import iso_utc, utcnow
from ..security import hash_password, verify_password

MAX_WEEKLY_CAPACITY = Decimal("168")


def serialize_user(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "weekly_capacity_hours": float(user.weekly_capacity_hours),
        "is_active": user.is_active,
        "created_at": iso_utc(user.created_at),
    }


def validate_display_name(value: str) -> str:
    name = (value or "").strip()
    if not name:
        raise ApiError(
            400,
            "validation_error",
            "Request validation failed",
            [{"field": "display_name", "message": "must not be empty"}],
        )
    if len(name) > 120:
        raise ApiError(
            400,
            "validation_error",
            "Request validation failed",
            [{"field": "display_name", "message": "must be at most 120 characters"}],
        )
    return name


def validate_weekly_capacity(value: float) -> Decimal:
    capacity = Decimal(str(value))
    if capacity <= 0 or capacity > MAX_WEEKLY_CAPACITY:
        raise ApiError(
            400,
            "validation_error",
            "Request validation failed",
            [
                {
                    "field": "weekly_capacity_hours",
                    "message": "must be greater than 0 and at most 168",
                }
            ],
        )
    return capacity.quantize(Decimal("0.01"))


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == normalize_email(email)))


def register_user(
    session: Session,
    *,
    email: str,
    password: str,
    display_name: str,
    role: GlobalRole = GlobalRole.MEMBER,
) -> User:
    normalized = normalize_email(email)
    if find_user_by_email(session, normalized) is not None:
        raise ApiError(409, "conflict", "An account with that email address already exists")
    user = User(
        email=normalized,
        password_hash=hash_password(password),
        display_name=validate_display_name(display_name),
        role=role,
        weekly_capacity_hours=Decimal("40.00"),
        is_active=True,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(user)
    session.commit()
    return user


def authenticate(session: Session, email: str, password: str) -> User:
    user = find_user_by_email(session, email)
    if user is None or not verify_password(password, user.password_hash):
        raise ApiError(401, "unauthorized", "Invalid email or password")
    if not user.is_active:
        raise ApiError(401, "unauthorized", "This account is not active")
    return user
