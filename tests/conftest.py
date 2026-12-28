from __future__ import annotations

import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import GlobalRole, User  # noqa: E402

TEST_SECRET = "test-secret-key-not-for-production"


@dataclass
class Actor:
    """A registered user together with the headers needed to act as them."""

    id: str
    email: str
    display_name: str
    token: str
    headers: dict
    role: str = "member"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite+pysqlite:///:memory:"),
        taskaty_secret_key=TEST_SECRET,
        taskaty_env="test",
        attachment_dir=str(tmp_path / "attachments"),
        alert_scheduler_enabled=False,
        max_attachment_bytes=1024 * 1024,
        # The bootstrap administrator is opt-in: no test inherits it from the environment.
        taskaty_bootstrap_admin_email=None,
        taskaty_bootstrap_admin_password=None,
    )


@pytest.fixture
def app(settings):
    application = create_app(settings=settings)
    Base.metadata.create_all(application.state.engine)
    try:
        yield application
    finally:
        Base.metadata.drop_all(application.state.engine)
        application.state.engine.dispose()


@pytest.fixture
def db(app):
    """A session on the same engine, for assertions on rows the API does not expose."""
    session = app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://taskaty.test") as http_client:
        yield http_client


@pytest.fixture
def make_user(client, db):
    async def _make_user(
        email: str = "ada@example.com",
        display_name: str = "Ada Lovelace",
        password: str = "password123",
        role: str | None = None,
    ) -> Actor:
        response = await client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "display_name": display_name},
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        user_id = payload["user"]["id"]
        if role is not None:
            db.expire_all()
            user = db.get(User, uuid.UUID(user_id))
            user.role = GlobalRole(role)
            db.commit()
        return Actor(
            id=user_id,
            email=email,
            display_name=display_name,
            token=payload["access_token"],
            headers={"Authorization": f"Bearer {payload['access_token']}"},
            role=role or "member",
        )

    return _make_user


@pytest.fixture
def make_task(client):
    async def _make_task(project_id: str, actor: Actor, **overrides) -> dict:
        payload = {"title": "Draft the launch plan"}
        payload.update(overrides)
        response = await client.post(
            f"/api/projects/{project_id}/tasks", json=payload, headers=actor.headers
        )
        assert response.status_code == 201, response.text
        return response.json()

    return _make_task


@pytest.fixture
async def workspace_with_project(client, make_user):
    owner = await make_user("owner@example.com", "Olive Owner")
    member = await make_user("member@example.com", "Mia Member")

    workspace = await client.post(
        "/api/workspaces", json={"name": "Platform"}, headers=owner.headers
    )
    assert workspace.status_code == 201, workspace.text
    workspace_id = workspace.json()["id"]

    invite = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": member.email, "role": "member"},
        headers=owner.headers,
    )
    assert invite.status_code == 201, invite.text

    project = await client.post(
        f"/api/workspaces/{workspace_id}/projects",
        json={"name": "Q1 Platform"},
        headers=owner.headers,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]

    milestone = await client.post(
        f"/api/projects/{project_id}/milestones",
        json={"title": "Beta", "target_date": "2026-06-30T00:00:00Z"},
        headers=owner.headers,
    )
    assert milestone.status_code == 201, milestone.text

    return {
        "owner": owner,
        "member": member,
        "workspace_id": workspace_id,
        "project_id": project_id,
        "milestone_id": milestone.json()["id"],
    }
