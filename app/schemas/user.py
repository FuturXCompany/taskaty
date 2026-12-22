"""User request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field, field_validator
from pydantic_core import PydanticCustomError

from ..models.enums import GlobalRole
from .common import StrictModel, require_text

CAPACITY_MESSAGE = "must be greater than 0 and at most 168"


def _check_capacity(value: float | None) -> float | None:
    if value is None:
        return None
    if value <= 0 or value > 168:
        raise PydanticCustomError("capacity_range", CAPACITY_MESSAGE)
    return value


class UserOut(StrictModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    weekly_capacity_hours: float
    is_active: bool
    created_at: datetime


class UserBrief(StrictModel):
    id: uuid.UUID
    display_name: str


class UserMeUpdate(StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    weekly_capacity_hours: float | None = None

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None

    @field_validator("weekly_capacity_hours")
    @classmethod
    def _capacity(cls, value: float | None) -> float | None:
        return _check_capacity(value)


class UserAdminUpdate(StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    weekly_capacity_hours: float | None = None
    is_active: bool | None = None

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        return require_text(value) if value is not None else None

    @field_validator("weekly_capacity_hours")
    @classmethod
    def _capacity(cls, value: float | None) -> float | None:
        return _check_capacity(value)


class UserRoleUpdate(StrictModel):
    role: GlobalRole
