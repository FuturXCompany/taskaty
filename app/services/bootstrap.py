"""Create the first administrator from the environment at startup.

A fresh deployment has no administrator: ``POST /api/auth/register`` always creates a
``member`` and no endpoint grants the global ``admin`` role. When
``TASKATY_BOOTSTRAP_ADMIN_EMAIL`` and ``TASKATY_BOOTSTRAP_ADMIN_PASSWORD`` are both set,
startup creates that account with the global ``admin`` role, so a new deployment can
administer accounts and run the deadline-alert sweep without anyone touching the database
by hand.

The bootstrap is idempotent — an account with that email is left untouched, so restarting
the container any number of times is safe — and it never logs the password.
"""

from __future__ import annotations

import logging

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..errors import ApiError, _message_for
from ..models import GlobalRole, User
from ..schemas.auth import RegisterRequest
from .users import find_user_by_email, register_user

logger = logging.getLogger("taskaty")

DEFAULT_DISPLAY_NAME = "Taskaty Admin"

EMAIL_VARIABLE = "TASKATY_BOOTSTRAP_ADMIN_EMAIL"
PASSWORD_VARIABLE = "TASKATY_BOOTSTRAP_ADMIN_PASSWORD"
NAME_VARIABLE = "TASKATY_BOOTSTRAP_ADMIN_NAME"

_VARIABLES = {
    "email": EMAIL_VARIABLE,
    "password": PASSWORD_VARIABLE,
    "display_name": NAME_VARIABLE,
}


class BootstrapAdminError(RuntimeError):
    """The bootstrap administrator configuration is unusable, so startup must stop."""


def bootstrap_admin(settings: Settings, session_factory: sessionmaker[Session]) -> User | None:
    """Create the first administrator when the environment asks for one.

    Returns the created administrator, the account that already exists, or ``None`` when
    neither variable is set. Raises :class:`BootstrapAdminError` when only one of the two
    variables is set or when the values break the registration rules, so a deployment is
    never silently left without an administrator.
    """
    payload = _bootstrap_payload(settings)
    if payload is None:
        return None

    session = session_factory()
    try:
        existing = find_user_by_email(session, payload.email)
        if existing is not None:
            _log_existing(existing)
            return existing
        try:
            user = register_user(
                session,
                email=str(payload.email),
                password=payload.password,
                display_name=payload.display_name,
                role=GlobalRole.ADMIN,
            )
        except (ApiError, IntegrityError):
            # Another process created the account between the lookup and the insert.
            session.rollback()
            existing = find_user_by_email(session, payload.email)
            if existing is None:
                raise
            _log_existing(existing)
            return existing
        logger.info(
            "Created the bootstrap administrator %s with the global admin role", user.email
        )
        return user
    finally:
        session.close()


def _log_existing(user: User) -> None:
    logger.info(
        "Bootstrap administrator %s already exists; leaving the account untouched", user.email
    )


def _bootstrap_payload(settings: Settings) -> RegisterRequest | None:
    """Validate the environment into a registration payload, or ``None`` when unset."""
    email = (settings.taskaty_bootstrap_admin_email or "").strip()
    password = settings.taskaty_bootstrap_admin_password or ""
    display_name = (settings.taskaty_bootstrap_admin_name or "").strip() or DEFAULT_DISPLAY_NAME

    has_email = bool(email)
    has_password = bool(password.strip())
    if not has_email and not has_password:
        return None
    if has_email != has_password:
        raise BootstrapAdminError(
            f"{EMAIL_VARIABLE} and {PASSWORD_VARIABLE} must be set together: set both to "
            "create the first administrator at startup, or neither to skip it"
        )
    try:
        # The same rules as POST /api/auth/register: email format, password length, name.
        return RegisterRequest(email=email, password=password, display_name=display_name)
    except ValidationError as exc:
        raise BootstrapAdminError(
            "Invalid bootstrap administrator configuration: " + _describe(exc)
        ) from exc


def _describe(exc: ValidationError) -> str:
    """Name the environment variable behind every invalid value, never the value itself."""
    parts = []
    for error in exc.errors():
        location = error.get("loc") or ()
        field = str(location[0]) if location else "value"
        parts.append(f"{_VARIABLES.get(field, field)}: {_message_for(error)}")
    return "; ".join(parts) or "the configuration is invalid"
