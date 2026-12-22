from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.models import User
from tests.conftest import TEST_SECRET


def _token(user_id: str, *, secret: str = TEST_SECRET, delta: timedelta = timedelta(hours=1)) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


async def test_register_returns_user_and_token(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "password123", "display_name": "Ada Lovelace"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 720 * 60
    assert body["access_token"]
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["display_name"] == "Ada Lovelace"
    assert body["user"]["role"] == "member"
    assert body["user"]["weekly_capacity_hours"] == 40.0
    assert body["user"]["is_active"] is True
    assert body["user"]["created_at"].endswith("Z")
    assert "password_hash" not in body["user"]


async def test_register_stores_an_argon2_hash(client, db):
    await client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "password123", "display_name": "Ada"},
    )
    db.expire_all()
    user = db.scalars(select(User)).one()
    assert user.password_hash != "password123"
    assert user.password_hash.startswith("$argon2")


async def test_register_rejects_a_duplicate_email(client, make_user):
    await make_user("ada@example.com")
    response = await client.post(
        "/api/auth/register",
        json={"email": "ADA@example.com", "password": "password123", "display_name": "Ada"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_register_rejects_a_short_password(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "short", "display_name": "Ada"},
    )
    assert response.status_code == 400
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["fields"][0]["field"] == "password"


async def test_register_rejects_an_invalid_email(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "not-an-email", "password": "password123", "display_name": "Ada"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "email"


async def test_login_returns_a_token(client, make_user):
    await make_user("ada@example.com", "Ada Lovelace", "password123")
    response = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "password123"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "ada@example.com"
    assert body["access_token"]


async def test_login_rejects_a_bad_password(client, make_user):
    await make_user("ada@example.com", "Ada Lovelace", "password123")
    response = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_me_requires_a_token(client):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_me_rejects_an_expired_token(client, make_user):
    actor = await make_user()
    token = _token(actor.id, delta=timedelta(hours=-1))
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_me_rejects_a_token_signed_with_another_secret(client, make_user):
    actor = await make_user()
    token = _token(actor.id, secret="a-different-secret")
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_me_rejects_a_malformed_token(client):
    response = await client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401


async def test_me_rejects_a_token_for_a_missing_user(client):
    token = _token(str(uuid.uuid4()))
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_me_returns_the_profile(client, make_user):
    actor = await make_user("ada@example.com", "Ada Lovelace")
    response = await client.get("/api/auth/me", headers=actor.headers)
    assert response.status_code == 200
    assert response.json()["id"] == actor.id


async def test_update_me_changes_display_name_and_capacity(client, make_user):
    actor = await make_user()
    response = await client.patch(
        "/api/users/me",
        json={"display_name": "Ada Byron", "weekly_capacity_hours": 32.5},
        headers=actor.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["display_name"] == "Ada Byron"
    assert response.json()["weekly_capacity_hours"] == 32.5


async def test_update_me_rejects_capacity_out_of_range(client, make_user):
    actor = await make_user()
    for value in (0, -4, 168.5):
        response = await client.patch(
            "/api/users/me", json={"weekly_capacity_hours": value}, headers=actor.headers
        )
        assert response.status_code == 400, value
        error = response.json()["error"]
        assert error["fields"] == [
            {
                "field": "weekly_capacity_hours",
                "message": "must be greater than 0 and at most 168",
            }
        ]


async def test_update_me_rejects_unknown_fields(client, make_user):
    actor = await make_user()
    response = await client.patch(
        "/api/users/me", json={"role": "admin"}, headers=actor.headers
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "role"


async def test_admin_can_list_users(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    await make_user("bob@example.com", "Bob Member")
    response = await client.get("/api/users", headers=admin.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 50
    assert body["offset"] == 0


async def test_admin_can_filter_users_by_role_and_query(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    await make_user("bob@example.com", "Bob Member")
    response = await client.get("/api/users", params={"role": "admin"}, headers=admin.headers)
    assert response.status_code == 200
    assert [item["email"] for item in response.json()["items"]] == ["admin@example.com"]

    response = await client.get("/api/users", params={"q": "bob"}, headers=admin.headers)
    assert [item["email"] for item in response.json()["items"]] == ["bob@example.com"]


async def test_member_and_project_manager_cannot_list_users(client, make_user):
    member = await make_user("member@example.com", "Mia Member")
    manager = await make_user("pm@example.com", "Pat Manager", role="project_manager")
    for actor in (member, manager):
        response = await client.get("/api/users", headers=actor.headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


async def test_admin_can_change_a_global_role(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    target = await make_user("bob@example.com", "Bob Member")
    response = await client.patch(
        f"/api/users/{target.id}/role", json={"role": "project_manager"}, headers=admin.headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "project_manager"


async def test_non_admin_cannot_change_a_global_role(client, make_user):
    actor = await make_user("pm@example.com", "Pat Manager", role="project_manager")
    target = await make_user("bob@example.com", "Bob Member")
    response = await client.patch(
        f"/api/users/{target.id}/role", json={"role": "admin"}, headers=actor.headers
    )
    assert response.status_code == 403


async def test_admin_can_deactivate_an_account(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    target = await make_user("bob@example.com", "Bob Member")
    response = await client.patch(
        f"/api/users/{target.id}", json={"is_active": False}, headers=admin.headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_active"] is False

    blocked = await client.get("/api/auth/me", headers=target.headers)
    assert blocked.status_code == 401

    login = await client.post(
        "/api/auth/login", json={"email": "bob@example.com", "password": "password123"}
    )
    assert login.status_code == 401


async def test_patching_an_unknown_user_returns_404(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    response = await client.patch(
        f"/api/users/{uuid.uuid4()}", json={"display_name": "Nobody"}, headers=admin.headers
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_patching_a_malformed_user_id_returns_404(client, make_user):
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    response = await client.patch(
        "/api/users/not-a-uuid", json={"display_name": "Nobody"}, headers=admin.headers
    )
    assert response.status_code == 404
