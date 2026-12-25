"""Shared helpers for the Taskaty end-to-end acceptance suite.

Every scenario drives the real HTTP API of the application — routers, services and
storage — through ``httpx`` against the FastAPI app, on a fresh in-memory SQLite
database per test (the fixtures come from ``tests/conftest.py``).

A failed expectation raises :class:`AcceptanceError` with a message that names the
acceptance criterion it checks, so a red build says which use case broke.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

# The acceptance criteria of the end-to-end suite, quoted in every failure message.
CRITERION_WIRING = "suite wiring — one documented command, wired into scripts/test"
CRITERION_LOUD = "readable failure message"
CRITERION_1 = "Scenario 1 — onboarding"
CRITERION_2 = "Scenario 2 — task lifecycle"
CRITERION_3 = "Scenario 3 — collaboration"
CRITERION_4 = "Scenario 4 — time tracking"
CRITERION_5 = "Scenario 5 — analytics"
CRITERION_6 = "Scenario 6 — RBAC"


class AcceptanceError(AssertionError):
    """An acceptance criterion of the Taskaty use cases is not met."""


def expect(condition: Any, criterion: str, message: str) -> None:
    """Assert ``condition`` and fail with a message naming the criterion."""
    if not condition:
        raise AcceptanceError(f"ACCEPTANCE CRITERION NOT MET — {criterion}: {message}")


def iso(delta: timedelta) -> str:
    """An ISO-8601 UTC timestamp ``delta`` away from now, e.g. ``2026-03-14T09:30:00Z``."""
    moment = (datetime.now(timezone.utc) + delta).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


async def api(
    client,
    method: str,
    path: str,
    *,
    criterion: str,
    status: int,
    actor: Any = None,
    **kwargs,
):
    """Call the API as ``actor`` and fail with a readable message on an unexpected status."""
    headers = dict(actor.headers) if actor is not None else {}
    response = await client.request(method, path, headers=headers, **kwargs)
    if response.status_code != status:
        raise AcceptanceError(
            f"ACCEPTANCE CRITERION NOT MET — {criterion}: {method} {path} answered "
            f"{response.status_code}, expected {status}. Body: {response.text[:400]}"
        )
    return response


async def create_task(client, project_id: str, actor: Any, criterion: str, **payload) -> dict:
    """Create a task in ``project_id`` as ``actor`` and return the created task detail."""
    response = await api(
        client,
        "POST",
        f"/api/projects/{project_id}/tasks",
        json=payload,
        actor=actor,
        criterion=criterion,
        status=201,
    )
    return response.json()


async def notifications(client, actor: Any, criterion: str) -> list[dict]:
    """Every notification of ``actor``, newest first."""
    response = await api(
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
    return [
        item["type"]
        for item in items
        if task_id is None or item["task_id"] == task_id
    ]


@dataclass
class Team:
    """A workspace with one member per workspace role, a project and a milestone."""

    admin: Any
    owner: Any
    manager: Any
    member: Any
    workspace_id: str
    project_id: str
    milestone_id: str
    workspace_name: str = "Platform"
    project_name: str = "Q1 Platform"
    milestone_title: str = "Beta"


async def onboard_team(client, make_user, *, criterion: str) -> Team:
    """Scenario 1: register a team, create a workspace, invite both members, plan a project.

    The account administrator grants the manager role through the API, the manager
    creates the workspace and becomes its owner, invites one plain member and one
    workspace manager, then creates a project with a target deadline and a milestone.
    """
    admin = await make_user("admin@taskaty.test", "Avery Admin", role="admin")
    owner = await make_user("morgan@taskaty.test", "Morgan Manager")
    member = await make_user("ada@taskaty.test", "Ada Lovelace")
    manager = await make_user("grace@taskaty.test", "Grace Hopper")

    promoted = await api(
        client,
        "PATCH",
        f"/api/users/{owner.id}/role",
        json={"role": "project_manager"},
        actor=admin,
        criterion=criterion,
        status=200,
    )
    expect(
        promoted.json()["role"] == "project_manager",
        criterion,
        "the account administrator should be able to grant the project_manager role",
    )
    owner.role = "project_manager"

    workspace = await api(
        client,
        "POST",
        "/api/workspaces",
        json={"name": "Platform", "description": "Core platform work"},
        actor=owner,
        criterion=criterion,
        status=201,
    )
    workspace_id = workspace.json()["id"]

    for invitee, role in ((member, "member"), (manager, "manager")):
        invited = await api(
            client,
            "POST",
            f"/api/workspaces/{workspace_id}/members",
            json={"email": invitee.email, "role": role},
            actor=owner,
            criterion=criterion,
            status=201,
        )
        expect(
            invited.json()["role"] == role,
            criterion,
            f"{invitee.display_name} should be invited with the workspace role {role}",
        )

    project = await api(
        client,
        "POST",
        f"/api/workspaces/{workspace_id}/projects",
        json={
            "name": "Q1 Platform",
            "description": "Deliver the Q1 platform roadmap",
            "target_deadline": iso(timedelta(days=45)),
        },
        actor=owner,
        criterion=criterion,
        status=201,
    )
    project_id = project.json()["id"]

    milestone = await api(
        client,
        "POST",
        f"/api/projects/{project_id}/milestones",
        json={"title": "Beta", "target_date": iso(timedelta(days=30))},
        actor=owner,
        criterion=criterion,
        status=201,
    )

    return Team(
        admin=admin,
        owner=owner,
        manager=manager,
        member=member,
        workspace_id=workspace_id,
        project_id=project_id,
        milestone_id=milestone.json()["id"],
    )
