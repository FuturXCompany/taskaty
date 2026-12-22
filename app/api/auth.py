from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas.auth import AuthResponse, LoginRequest, RegisterRequest
from ..schemas.user import UserOut
from ..security import create_access_token, get_current_user
from ..services.users import authenticate, register_user, serialize_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_response(user: User, settings) -> dict:
    token, expires_in = create_access_token(user.id, settings)
    return {
        "user": serialize_user(user),
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


@router.post("/register", status_code=201, response_model=AuthResponse)
def register(payload: RegisterRequest, request: Request, session: Session = Depends(get_db)):
    user = register_user(
        session,
        email=str(payload.email),
        password=payload.password,
        display_name=payload.display_name,
    )
    return _auth_response(user, request.app.state.settings)


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, request: Request, session: Session = Depends(get_db)):
    user = authenticate(session, str(payload.email), payload.password)
    return _auth_response(user, request.app.state.settings)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)
