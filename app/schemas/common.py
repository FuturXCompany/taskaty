"""Shared request/response building blocks."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict
from pydantic_core import PydanticCustomError

T = TypeVar("T")


class StrictModel(BaseModel):
    """Base for every request schema: unknown fields are rejected with ``400``."""

    model_config = ConfigDict(extra="forbid")


class Page(BaseModel, Generic[T]):
    """The single pagination shape used by every paginated list endpoint."""

    items: list[T]
    total: int
    limit: int
    offset: int


def require_text(value: str, message: str = "must not be empty") -> str:
    stripped = value.strip()
    if not stripped:
        raise PydanticCustomError("empty_string", message)
    return stripped
