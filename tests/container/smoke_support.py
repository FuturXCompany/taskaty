"""Shared helpers for the Taskaty container smoke suite.

The suite drives a running Taskaty server over real HTTP — the process the container
image ships — against the base URL in ``TASKATY_BASE_URL``. Unlike the acceptance suite
it never calls the application in-process: every request goes through ``httpx`` to the
deployed service, so the container entrypoint, the migrations against the ``/data``
volume, the environment configuration, the real HTTP server and the compiled frontend
bundle are all exercised.

A failed expectation raises :class:`SmokeError` with a message that names the use case
it checks, so a red run says which feature of the shipped image broke.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest

BASE_URL_ENV = "TASKATY_BASE_URL"
ADMIN_EMAIL_ENV = "TASKATY_ADMIN_EMAIL"
ADMIN_PASSWORD_ENV = "TASKATY_ADMIN_PASSWORD"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
PASSWORD = "smoke-password-123"

# The use cases of the shipped image, quoted in every failure message.
CRITERION_SERVICE = "service is up — GET /healthz"
CRITERION_ACCOUNTS = "use case 1 — sign up, sign in and read the current user"
CRITERION_WORKSPACE = "use case 2 — workspace, invitations and members"
CRITERION_PROJECT = "use case 3 — project with a target deadline and a milestone"
CRITERION_TASK = "use case 4 — task breakdown, dependency and attachment"
CRITERION_WORKFLOW = "use case 5 — workflow, board, list and timeline"
CRITERION_COLLABORATION = "use case 6 — mention, blocker, approval and notifications"
CRITERION_TIME = "use case 7 — time entries and the timer"
CRITERION_ALERTS = "use case 8 — deadline-alert sweep"
CRITERION_ANALYTICS = "use case 9 — analytics and the status report"
CRITERION_RBAC = "use case 10 — a plain member is denied manager-only actions"
CRITERION_FRONTEND = "compiled frontend is served"
CRITERION_WIRING = "suite wiring — scripts/smoke and tests/container/README.md"


class SmokeError(AssertionError):
    """A use case of the shipped Taskaty image does not work."""


def expect(condition: Any, criterion: str, message: str) -> None:
    """Assert ``condition`` and fail with a message naming the use case."""
    if not condition:
        raise SmokeError(f"CONTAINER SMOKE CHECK NOT MET — {criterion}: {message}")


def iso(delta: timedelta) -> str:
    """An ISO-8601 UTC timestamp ``delta`` away from now, e.g. ``2026-03-14T09:30:00Z``."""
    moment = (datetime.now(timezone.utc) + delta).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


@dataclass
class Actor:
    """A registered account together with the headers needed to act as them."""

    id: str
    email: str
    display_name: str
    token: str
    headers: dict


def api(
    client,
    method: str,
    path: str,
    *,
    criterion: str,
    status: int,
    actor: Any = None,
    **kwargs,
):
    """Call the running server as ``actor`` and fail with a readable message."""
    headers = dict(actor.headers) if actor is not None else {}
    response = client.request(method, path, headers=headers, **kwargs)
    if response.status_code != status:
        raise SmokeError(
            f"CONTAINER SMOKE CHECK NOT MET — {criterion}: {method} {path} answered "
            f"{response.status_code}, expected {status}. Body: {response.text[:400]}"
        )
    return response


def register(
    client,
    *,
    email: str,
    display_name: str,
    criterion: str,
    password: str = PASSWORD,
) -> Actor:
    """Sign a new account up and return it with the token the sign-up response carries."""
    response = api(
        client,
        "POST",
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
        criterion=criterion,
        status=201,
    )
    payload = response.json()
    expect(
        bool(payload.get("access_token")),
        criterion,
        f"signing up {display_name} should return an access token",
    )
    return Actor(
        id=payload["user"]["id"],
        email=email,
        display_name=display_name,
        token=payload["access_token"],
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )


def sign_in(client, actor: Actor, *, criterion: str, password: str = PASSWORD) -> Actor:
    """Sign ``actor`` in over HTTP and refresh the token they act with."""
    response = api(
        client,
        "POST",
        "/api/auth/login",
        json={"email": actor.email, "password": password},
        criterion=criterion,
        status=200,
    )
    payload = response.json()
    expect(
        payload.get("token_type") == "bearer",
        criterion,
        f"signing in {actor.display_name} should return a bearer token",
    )
    expect(
        payload["user"]["id"] == actor.id,
        criterion,
        f"signing in {actor.email} should return the account that was registered",
    )
    expect(
        bool(payload.get("access_token")),
        criterion,
        f"signing in {actor.display_name} should return an access token",
    )
    actor.token = payload["access_token"]
    actor.headers = {"Authorization": f"Bearer {actor.token}"}
    return actor


def create_task(client, project_id: str, actor: Actor, criterion: str, **payload) -> dict:
    """Create a task in ``project_id`` as ``actor`` and return the created task detail."""
    response = api(
        client,
        "POST",
        f"/api/projects/{project_id}/tasks",
        json=payload,
        actor=actor,
        criterion=criterion,
        status=201,
    )
    return response.json()


def notifications(client, actor: Actor, criterion: str) -> list[dict]:
    """Every notification of ``actor``, newest first."""
    response = api(
        client,
        "GET",
        "/api/notifications",
        params={"limit": 200},
        actor=actor,
        criterion=criterion,
        status=200,
    )
    return response.json()["items"]


def types_for(items: list[dict], task_id: str | None = None) -> list[str]:
    """The notification types in ``items``, optionally restricted to one task."""
    return [item["type"] for item in items if task_id is None or item["task_id"] == task_id]


def admin_actor(client, criterion: str) -> Actor:
    """Sign in as the account administrator that runs the deadline-alert sweep.

    ``POST /api/jobs/deadline-alerts`` is a global-admin endpoint and Taskaty has no HTTP
    endpoint that grants the global admin role, so the credentials of an existing
    administrator are read from the environment. Without them the sweep cannot be driven
    over HTTP and the check is skipped rather than failed.
    """
    email = os.environ.get(ADMIN_EMAIL_ENV, "").strip()
    password = os.environ.get(ADMIN_PASSWORD_ENV, "")
    if not email or not password:
        pytest.skip(
            f"{ADMIN_EMAIL_ENV} and {ADMIN_PASSWORD_ENV} are not set: the deadline-alert "
            "sweep is a global-admin endpoint and Taskaty has no HTTP endpoint that grants "
            "the global admin role, so the sweep is only checked when the credentials of "
            "an existing administrator are provided (see tests/container/README.md)"
        )
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    if response.status_code != 200:
        raise SmokeError(
            f"CONTAINER SMOKE CHECK NOT MET — {criterion}: the administrator account "
            f"{email} could not sign in ({response.status_code}). Body: {response.text[:400]}"
        )
    payload = response.json()
    actor = Actor(
        id=payload["user"]["id"],
        email=email,
        display_name=payload["user"]["display_name"],
        token=payload["access_token"],
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    probe = client.get("/api/users", headers=actor.headers)
    if probe.status_code == 403:
        raise SmokeError(
            f"CONTAINER SMOKE CHECK NOT MET — {criterion}: {email} is not a global admin "
            "account, so it cannot run the deadline-alert sweep"
        )
    return actor


@dataclass
class Journey:
    """The state one smoke run builds up, use case after use case."""

    client: httpx.Client
    run_id: str
    owner: Actor | None = None
    member: Actor | None = None
    manager: Actor | None = None
    workspace_id: str | None = None
    project_id: str | None = None
    milestone_id: str | None = None
    prerequisite_id: str | None = None
    task_id: str | None = None
    subtask_id: str | None = None
    attachment_id: str | None = None
    collab_task_id: str | None = None
    due_soon_id: str | None = None
    past_due_id: str | None = None
    about_to_be_late_id: str | None = None
    logged_total: float | None = None

    def require(self, name: str, criterion: str):
        """The value an earlier use case produced, or a readable failure."""
        value = getattr(self, name)
        if value is None:
            raise SmokeError(
                f"CONTAINER SMOKE CHECK NOT MET — {criterion}: the earlier use case that "
                f"creates {name.replace('_', ' ')} did not complete, so this check cannot run"
            )
        return value
