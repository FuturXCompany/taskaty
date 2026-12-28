"""The first administrator is created from the environment at startup (issue #25).

``POST /api/auth/register`` always creates a ``member`` and no endpoint grants the global
``admin`` role, so a fresh deployment has no administrator. These tests drive the real
application lifespan — the code the server runs when it starts — and assert every
criterion of the bootstrap: the account is created with the global ``admin`` role, a
second startup leaves it untouched, a half-configured or invalid environment stops startup
with a message naming the variable, and an environment with neither variable changes
nothing.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.config import Settings
from app.db import Base
from app.main import create_app
from app.models import GlobalRole, User
from app.services.bootstrap import BootstrapAdminError, bootstrap_admin

ADMIN_EMAIL = "Admin@Example.com"
NORMALIZED_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"


@asynccontextmanager
async def _startup(application):
    """Run the application lifespan, exactly as the server does when it starts."""
    async with application.router.lifespan_context(application):
        yield application


def _client(application) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=application), base_url="http://taskaty.test")


def _users(application) -> list[User]:
    session = application.state.session_factory()
    try:
        return list(session.scalars(select(User)).all())
    finally:
        session.close()


@pytest.fixture
def bootstrap_app(settings):
    """Build an application with the bootstrap variables set, cleaned up after the test."""
    applications = []

    def _build(**overrides):
        application = create_app(settings=settings.model_copy(update=overrides))
        Base.metadata.create_all(application.state.engine)
        applications.append(application)
        return application

    yield _build

    for application in applications:
        Base.metadata.drop_all(application.state.engine)
        application.state.engine.dispose()


def test_settings_read_the_bootstrap_variables_from_the_environment(monkeypatch):
    monkeypatch.setenv("TASKATY_BOOTSTRAP_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("TASKATY_BOOTSTRAP_ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("TASKATY_BOOTSTRAP_ADMIN_NAME", "Root Admin")

    settings = Settings()

    assert settings.taskaty_bootstrap_admin_email == "admin@example.com"
    assert settings.taskaty_bootstrap_admin_password == ADMIN_PASSWORD
    assert settings.taskaty_bootstrap_admin_name == "Root Admin"


def test_the_bootstrap_admin_name_defaults_to_taskaty_admin(monkeypatch):
    monkeypatch.delenv("TASKATY_BOOTSTRAP_ADMIN_NAME", raising=False)

    assert Settings().taskaty_bootstrap_admin_name == "Taskaty Admin"


async def test_startup_creates_the_administrator_from_the_environment(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=ADMIN_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    async with _startup(application):
        pass

    users = _users(application)
    assert len(users) == 1
    admin = users[0]
    # The same email normalisation as registration.
    assert admin.email == NORMALIZED_EMAIL
    assert admin.role == GlobalRole.ADMIN
    assert admin.display_name == "Taskaty Admin"
    assert admin.is_active is True
    # The same Argon2 hashing as registration: never the plain password.
    assert admin.password_hash != ADMIN_PASSWORD
    assert admin.password_hash.startswith("$argon2")


async def test_startup_uses_the_configured_display_name(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
        taskaty_bootstrap_admin_name="Root Admin",
    )

    async with _startup(application):
        pass

    assert _users(application)[0].display_name == "Root Admin"


async def test_the_bootstrapped_administrator_can_sign_in(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=ADMIN_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    async with _startup(application):
        async with _client(application) as client:
            response = await client.post(
                "/api/auth/login",
                json={"email": NORMALIZED_EMAIL, "password": ADMIN_PASSWORD},
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["user"]["email"] == NORMALIZED_EMAIL
            assert body["user"]["role"] == "admin"
            assert body["access_token"]
            # The password is never returned by any endpoint.
            assert ADMIN_PASSWORD not in response.text
            assert "password_hash" not in body["user"]

            me = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {body['access_token']}"},
            )
            assert me.status_code == 200, me.text
            assert ADMIN_PASSWORD not in me.text


async def test_a_second_startup_leaves_the_existing_administrator_untouched(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    async with _startup(application):
        pass

    session = application.state.session_factory()
    try:
        first = session.scalars(select(User)).one()
        first_id = first.id
        first_hash = first.password_hash
        # An operator changed the account after the first start: the bootstrap must not undo it.
        first.display_name = "Renamed Admin"
        first.role = GlobalRole.MEMBER
        session.commit()
    finally:
        session.close()

    async with _startup(application):
        pass

    users = _users(application)
    assert len(users) == 1
    assert users[0].id == first_id
    assert users[0].password_hash == first_hash
    assert users[0].display_name == "Renamed Admin"
    assert users[0].role == GlobalRole.MEMBER


async def test_a_second_bootstrap_with_another_password_keeps_the_existing_account(
    bootstrap_app, settings
):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )
    async with _startup(application):
        pass

    other = settings.model_copy(
        update={
            "taskaty_bootstrap_admin_email": NORMALIZED_EMAIL,
            "taskaty_bootstrap_admin_password": "a-different-password",
        }
    )
    bootstrap_admin(other, application.state.session_factory)

    async with _client(application) as client:
        original = await client.post(
            "/api/auth/login",
            json={"email": NORMALIZED_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert original.status_code == 200, original.text
        replacement = await client.post(
            "/api/auth/login",
            json={"email": NORMALIZED_EMAIL, "password": "a-different-password"},
        )
        assert replacement.status_code == 401


async def test_startup_fails_when_only_the_email_is_set(bootstrap_app):
    application = bootstrap_app(taskaty_bootstrap_admin_email=NORMALIZED_EMAIL)

    with pytest.raises(BootstrapAdminError) as error:
        async with _startup(application):
            pass

    message = str(error.value)
    assert "TASKATY_BOOTSTRAP_ADMIN_EMAIL" in message
    assert "TASKATY_BOOTSTRAP_ADMIN_PASSWORD" in message
    assert _users(application) == []


async def test_startup_fails_when_only_the_password_is_set(bootstrap_app):
    application = bootstrap_app(taskaty_bootstrap_admin_password=ADMIN_PASSWORD)

    with pytest.raises(BootstrapAdminError) as error:
        async with _startup(application):
            pass

    message = str(error.value)
    assert "TASKATY_BOOTSTRAP_ADMIN_EMAIL" in message
    assert "TASKATY_BOOTSTRAP_ADMIN_PASSWORD" in message
    assert _users(application) == []


async def test_startup_fails_when_the_password_is_too_short(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password="short",
    )

    with pytest.raises(BootstrapAdminError) as error:
        async with _startup(application):
            pass

    message = str(error.value)
    assert "TASKATY_BOOTSTRAP_ADMIN_PASSWORD" in message
    assert "at least 8 characters" in message
    # The value itself is never echoed back.
    assert "short" not in message
    assert _users(application) == []


async def test_startup_fails_when_the_email_is_not_an_email_address(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email="not-an-email",
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    with pytest.raises(BootstrapAdminError) as error:
        async with _startup(application):
            pass

    assert "TASKATY_BOOTSTRAP_ADMIN_EMAIL" in str(error.value)
    assert _users(application) == []


async def test_startup_creates_nothing_when_neither_variable_is_set(bootstrap_app):
    application = bootstrap_app()

    async with _startup(application):
        async with _client(application) as client:
            health = await client.get("/healthz")
            assert health.status_code == 200, health.text

    assert _users(application) == []


async def test_the_bootstrapped_administrator_can_call_the_admin_only_endpoints(bootstrap_app):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    async with _startup(application):
        async with _client(application) as client:
            login = await client.post(
                "/api/auth/login",
                json={"email": NORMALIZED_EMAIL, "password": ADMIN_PASSWORD},
            )
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            alerts = await client.post("/api/jobs/deadline-alerts", json={}, headers=headers)
            assert alerts.status_code == 200, alerts.text
            assert alerts.json()["reminders_created"] == 0
            assert alerts.json()["ran_at"].endswith("Z")

            users = await client.get("/api/users", headers=headers)
            assert users.status_code == 200, users.text
            assert [item["email"] for item in users.json()["items"]] == [NORMALIZED_EMAIL]
            assert ADMIN_PASSWORD not in users.text

            role_change = await client.patch(
                f"/api/users/{login.json()['user']['id']}/role",
                json={"role": "admin"},
                headers=headers,
            )
            assert role_change.status_code == 200, role_change.text


async def test_the_password_is_never_logged(bootstrap_app, caplog):
    application = bootstrap_app(
        taskaty_bootstrap_admin_email=NORMALIZED_EMAIL,
        taskaty_bootstrap_admin_password=ADMIN_PASSWORD,
    )

    with caplog.at_level(logging.DEBUG):
        async with _startup(application):
            pass

    assert ADMIN_PASSWORD not in caplog.text
    # The account is reported, without the secret.
    assert NORMALIZED_EMAIL in caplog.text
