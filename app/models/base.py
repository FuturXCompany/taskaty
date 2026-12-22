from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; every stored value is UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso_utc(value: datetime | None) -> str | None:
    """ISO-8601 UTC with a Z suffix, second precision (docs/architecture.md 5.0)."""
    if value is None:
        return None
    aware = as_utc(value)
    assert aware is not None
    return aware.replace(microsecond=0).isoformat().replace("+00:00", "Z")
