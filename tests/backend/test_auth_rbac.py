"""Issue #4 - authentication and role-based access control."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.models import User
from tests.conftest import TEST_SECRET


async def test_register_creates_user_with_hashed_password(client, db):
    response = await client.post(
        "/api/auth/register",
        json={"email": "Ada@Example.com", "password": "supersecret", "display_name": "Ada Lovelace"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 720 * 60
    assert body["access_token"]
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["role"] == "member"
    assert body["user"]["weekly_capacity_hours"] == 40.0
    assert "password_hash" not in body["user"]

    db.rollback()
    user = db.get(User, uuid.UUID(body["user"]["id"]))
    assert user.password_hash != "supersecret"
    assert user.password_hash.startswith("$argon2id$")


async def test_register_rejects_duplicate_email(client, make_user):
    await make_user("ada@example.com")
    response = await client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "supersecret", "display_name": "Ada Again"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    "payload,field",
    [
        ({"email": "not-an-email", "password": "supersecret", "display_name": "Ada"}, "email"),
        ({"email": "ada@example.com", "password": "short", "display_name": "Ada"}, "password"),
        ({"email": "ada@example.com", "password": "supersecret"}, "display_name"),
    ],
)
async def test_register_validates_input(client, payload, field):
    response = await client.post("/api/auth/register", json=payload)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in [entry["field"] for entry in error["fields"]]


async def test_login_returns_token_and_me_returns_role(client, make_user):
    user = await make_user("ada@example.com", role="project_manager")
    response = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "password123"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "project_manager"

    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == user["id"]
    assert me.json()["role"] == "project_manager"


async def test_login_rejects_bad_credentials(client, make_user):
    await make_user("ada@example.com")
    wrong_password = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "wrongpassword"}
    )
    assert wrong_password.status_code == 401
    unknown_user = await client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "password123"}
    )
    assert unknown_user.status_code == 401


async def test_protected_endpoint_without_token_returns_401(client):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_invalid_and_expired_tokens_return_401(client, make_user):
    user = await make_user("ada@example.com")
    invalid = await client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert invalid.status_code == 401

    expired_token = jwt.encode(
        {
            "sub": user["id"],
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
        },
        TEST_SECRET,
        algorithm="HS256",
    )
    expired = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert expired.status_code == 401


async def test_deactivated_account_returns_401(client, make_user, db):
    admin = await make_user("admin@example.com", role="admin")
    user = await make_user("ada@example.com")
    response = await client.patch(
        f"/api/users/{user['id']}", json={"is_active": False}, headers=admin["headers"]
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    blocked = await client.get("/api/auth/me", headers=user["headers"])
    assert blocked.status_code == 401


async def test_admin_can_list_users_and_change_roles(client, make_user):
    admin = await make_user("admin@example.com", role="admin")
    target = await make_user("ada@example.com")

    listing = await client.get("/api/users", headers=admin["headers"])
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert body["limit"] == 50
    assert body["offset"] == 0
    assert {item["email"] for item in body["items"]} == {"admin@example.com", "ada@example.com"}

    filtered = await client.get("/api/users?role=admin", headers=admin["headers"])
    assert [item["email"] for item in filtered.json()["items"]] == ["admin@example.com"]

    changed = await client.patch(
        f"/api/users/{target['id']}/role", json={"role": "project_manager"}, headers=admin["headers"]
    )
    assert changed.status_code == 200
    assert changed.json()["role"] == "project_manager"


async def test_non_admin_gets_403_on_user_management(client, make_user):
    manager = await make_user("pm@example.com", role="project_manager")
    member = await make_user("ada@example.com")
    for headers in (manager["headers"], member["headers"]):
        listing = await client.get("/api/users", headers=headers)
        assert listing.status_code == 403
        assert listing.json()["error"]["code"] == "forbidden"
        role_change = await client.patch(
            f"/api/users/{member['id']}/role", json={"role": "admin"}, headers=headers
        )
        assert role_change.status_code == 403


async def test_unknown_role_is_rejected_with_400(client, make_user):
    admin = await make_user("admin@example.com", role="admin")
    target = await make_user("ada@example.com")
    response = await client.patch(
        f"/api/users/{target['id']}/role", json={"role": "superuser"}, headers=admin["headers"]
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "role"


async def test_profile_update_and_capacity_validation(client, make_user):
    user = await make_user("ada@example.com")
    updated = await client.patch(
        "/api/users/me",
        json={"display_name": "Ada L.", "weekly_capacity_hours": 32.5},
        headers=user["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Ada L."
    assert updated.json()["weekly_capacity_hours"] == 32.5

    for bad_value in (0, -5, 200):
        response = await client.patch(
            "/api/users/me", json={"weekly_capacity_hours": bad_value}, headers=user["headers"]
        )
        assert response.status_code == 400
        assert response.json()["error"]["fields"][0]["field"] == "weekly_capacity_hours"


async def test_unknown_field_is_rejected(client, make_user):
    user = await make_user("ada@example.com")
    response = await client.patch(
        "/api/users/me", json={"nickname": "ada"}, headers=user["headers"]
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "nickname"
