from __future__ import annotations

from pydantic import EmailStr, Field

from .common import ApiModel, ResponseModel
from .user import UserOut


class RegisterRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)


class LoginRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(ResponseModel):
    user: UserOut
    access_token: str
    token_type: str = "bearer"
    expires_in: int
