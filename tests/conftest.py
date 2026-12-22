"""Shared fixtures for the Taskaty test suite.

Every test gets its own in-memory SQLite database through a ``StaticPool``
engine, so the FastAPI app, the service layer and the direct ``db`` session all
see the same data and nothing is written to disk.
"""

from __future__ import annotations

import os
import uuid
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from httpx import ASGITransport

os.environ.setdefault("TASKATY_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("TASKATY_SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("ALERT_SCHEDULER_ENABLED", "false")

from app.config import Settings  # noqa: E402
from app.db import Base, make_engine, make_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402

TEST_SECRET = "test-secret-key-not-for-production"


@pytest.fixture
def engine():
    eng = make_engine(os.environ["DATABASE_URL"])
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        taskaty_secret_key=TEST_SECRET,
        taskaty_env="test",
        attachment_dir=str(tmp_path / "attachments"),
        max_attachment_bytes=4096,
        reminder_window_hours=24,
        upcoming_deadline_days=7,
        alert_scheduler_enabled=False,
        access_token_ttl_minutes=720,
    )


@pytest.fixture
def app(settings, engine):
    return create_app(settings=settings, engine=engine)


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://taskaty.test") as http_client:
        yield http_client


@pytest.fixture
def db(engine):
    session = make_sessionmaker(engine)()
    yield session
    session.close()


@pytest.fixture
def make_user(client, db):
    async def _make(
        email: str,
        role: str = "member",
        password: str = "password123",
        display_name: str | None = None,
        weekly_capacity_hours: float | None = None,
    ) -> dict:
        display_name = display_name or email.split("@")[0].replace(".", " ").title()
        response = await client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "display_name": display_name},
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        user_id = payload["user"]["id"]
        if role != "member" or weekly_capacity_hours is not None:
            db.rollback()
            user = db.get(User, uuid.UUID(user_id))
            if role != "member":
                user.role = role
            if weekly_capacity_hours is not None:
                user.weekly_capacity_hours = Decimal(str(weekly_capacity_hours))
            db.commit()
        return {
            "id": user_id,
            "email": email,
            "password": password,
            "display_name": display_name,
            "token": payload["access_token"],
            "headers": {"Authorization": f"Bearer {payload['access_token']}"},
            "user": payload["user"],
        }

    return _make


@pytest.fixture
def workspace_with_project(client, make_user):
    async def _make() -> SimpleNamespace:
        owner = await make_user("owner@example.com", role="project_manager", display_name="Olive Owner")
        ada = await make_user("ada@example.com", display_name="Ada Lovelace")
        grace = await make_user("grace@example.com", display_name="Grace Hopper")

        workspace = (
            await client.post(
                "/api/workspaces",
                json={"name": "Platform", "description": "Core platform work"},
                headers=owner["headers"],
            )
        ).json()
        for member in (ada, grace):
            response = await client.post(
                f"/api/workspaces/{workspace['id']}/members",
                json={"email": member["email"], "role": "member"},
                headers=owner["headers"],
            )
            assert response.status_code == 201, response.text

        project = (
            await client.post(
                f"/api/workspaces/{workspace['id']}/projects",
                json={
                    "name": "Q1 Platform",
                    "description": "Deliver the Q1 platform roadmap",
                    "target_deadline": "2026-03-31T00:00:00Z",
                },
                headers=owner["headers"],
            )
        ).json()
        milestone = (
            await client.post(
                f"/api/projects/{project['id']}/milestones",
                json={"title": "Beta", "target_date": "2026-02-15T00:00:00Z"},
                headers=owner["headers"],
            )
        ).json()
        return SimpleNamespace(
            owner=owner,
            ada=ada,
            grace=grace,
            members=[ada, grace],
            workspace=workspace,
            project=project,
            milestone=milestone,
        )

    return _make
