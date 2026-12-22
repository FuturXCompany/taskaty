from __future__ import annotations

from app.models.enums import GlobalRole

from .common import ApiModel, ResponseModel


class UserOut(ResponseModel):
    id: str
    email: str
    display_name: str
    role: GlobalRole
    weekly_capacity_hours: float
    is_active: bool
    created_at: str


class UserUpdateMeRequest(ApiModel):
    display_name: str | None = None
    weekly_capacity_hours: float | None = None


class UserUpdateRequest(ApiModel):
    display_name: str | None = None
    weekly_capacity_hours: float | None = None
    is_active: bool | None = None


class UserRoleUpdateRequest(ApiModel):
    role: GlobalRole
