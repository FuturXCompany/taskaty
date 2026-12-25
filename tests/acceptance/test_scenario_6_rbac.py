"""Scenario 6 — access control across the journey.

A plain member cannot perform manager-only actions, a non-member gets ``403`` on every
workspace resource, and workspaces never leak into each other.
"""

from __future__ import annotations

from datetime import timedelta

from support import CRITERION_6, api, create_task, expect, iso


async def test_a_plain_member_is_denied_manager_actions(client, team, make_user):
    newcomer = await make_user("nina@taskaty.test", "Nina New")
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_6,
        title="Members can work on this",
        assignee_ids=[team.member.id],
    )

    # Analytics and the status report are manager-only.
    for path in (
        f"/api/projects/{team.project_id}/analytics/workload",
        f"/api/projects/{team.project_id}/analytics/velocity",
        f"/api/projects/{team.project_id}/analytics/milestones",
        f"/api/projects/{team.project_id}/reports/status",
    ):
        denied = await api(
            client, "GET", path, actor=team.member, criterion=CRITERION_6, status=403
        )
        expect(
            denied.json()["error"]["code"] == "forbidden",
            CRITERION_6,
            f"{path} should answer 403 with the code forbidden",
        )

    # Member management is manager-only.
    await api(
        client,
        "POST",
        f"/api/workspaces/{team.workspace_id}/members",
        json={"email": newcomer.email, "role": "member"},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "PATCH",
        f"/api/workspaces/{team.workspace_id}/members/{team.manager.id}",
        json={"role": "member"},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "DELETE",
        f"/api/workspaces/{team.workspace_id}/members/{team.manager.id}",
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )

    # Restructuring the workspace and its projects is manager-only.
    await api(
        client,
        "POST",
        f"/api/workspaces/{team.workspace_id}/projects",
        json={"name": "Not allowed"},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "POST",
        f"/api/projects/{team.project_id}/milestones",
        json={"title": "Not allowed", "target_date": iso(timedelta(days=60))},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "PATCH",
        f"/api/workspaces/{team.workspace_id}",
        json={"name": "Renamed"},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "DELETE",
        f"/api/workspaces/{team.workspace_id}",
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )

    # Account-level administration is out of reach for a workspace member too.
    await api(client, "GET", "/api/users", actor=team.member, criterion=CRITERION_6, status=403)
    await api(
        client,
        "POST",
        "/api/jobs/deadline-alerts",
        json={},
        actor=team.member,
        criterion=CRITERION_6,
        status=403,
    )

    # The same member can still do the day-to-day work.
    await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "On it"},
        actor=team.member,
        criterion=CRITERION_6,
        status=201,
    )
    moved = await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "in_progress"},
        actor=team.member,
        criterion=CRITERION_6,
        status=200,
    )
    expect(
        moved.json()["status"] == "in_progress",
        CRITERION_6,
        "a plain member may move a task's status",
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/time-entries",
        json={"hours": 1},
        actor=team.member,
        criterion=CRITERION_6,
        status=201,
    )


async def test_a_non_member_gets_403_on_every_workspace_resource(client, team, make_user):
    outsider = await make_user("otto@taskaty.test", "Otto Outsider")
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_6,
        title="Members only",
        assignee_ids=[team.member.id],
    )

    for path in (
        f"/api/workspaces/{team.workspace_id}",
        f"/api/workspaces/{team.workspace_id}/members",
        f"/api/workspaces/{team.workspace_id}/projects",
        f"/api/projects/{team.project_id}",
        f"/api/projects/{team.project_id}/board",
        f"/api/projects/{team.project_id}/tasks",
        f"/api/tasks/{task['id']}",
        f"/api/tasks/{task['id']}/comments",
        f"/api/tasks/{task['id']}/time-entries",
        f"/api/projects/{team.project_id}/analytics/workload",
    ):
        denied = await api(
            client, "GET", path, actor=outsider, criterion=CRITERION_6, status=403
        )
        expect(
            denied.json()["error"]["code"] == "forbidden",
            CRITERION_6,
            f"{path} should answer 403 with the code forbidden for a non-member",
        )

    # Writing is refused as well.
    await api(
        client,
        "POST",
        f"/api/projects/{team.project_id}/tasks",
        json={"title": "Sneaky"},
        actor=outsider,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Let me in"},
        actor=outsider,
        criterion=CRITERION_6,
        status=403,
    )
    await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "completed"},
        actor=outsider,
        criterion=CRITERION_6,
        status=403,
    )

    # The outsider's workspace list does not leak the workspace.
    listed = await api(
        client, "GET", "/api/workspaces", actor=outsider, criterion=CRITERION_6, status=200
    )
    expect(
        listed.json()["total"] == 0,
        CRITERION_6,
        "a non-member should not see the workspace in their workspace list",
    )


async def test_workspaces_are_isolated_from_each_other(client, team, make_user):
    outsider = await make_user("otto@taskaty.test", "Otto Outsider")
    other_workspace = await api(
        client,
        "POST",
        "/api/workspaces",
        json={"name": "Other team"},
        actor=outsider,
        criterion=CRITERION_6,
        status=201,
    )
    other_workspace_id = other_workspace.json()["id"]
    other_project = await api(
        client,
        "POST",
        f"/api/workspaces/{other_workspace_id}/projects",
        json={"name": "Other project"},
        actor=outsider,
        criterion=CRITERION_6,
        status=201,
    )
    other_project_id = other_project.json()["id"]
    other_task = await create_task(
        client, other_project_id, outsider, CRITERION_6, title="Their work"
    )

    # The team cannot reach the other workspace's data.
    for path in (
        f"/api/workspaces/{other_workspace_id}",
        f"/api/projects/{other_project_id}",
        f"/api/tasks/{other_task['id']}",
    ):
        await api(client, "GET", path, actor=team.owner, criterion=CRITERION_6, status=403)

    # The other workspace cannot reach the team's data.
    await api(
        client,
        "GET",
        f"/api/workspaces/{team.workspace_id}",
        actor=outsider,
        criterion=CRITERION_6,
        status=403,
    )

    # An account administrator is not a workspace superuser either.
    await api(
        client,
        "GET",
        f"/api/workspaces/{team.workspace_id}",
        actor=team.admin,
        criterion=CRITERION_6,
        status=403,
    )
    admin_workspaces = await api(
        client, "GET", "/api/workspaces", actor=team.admin, criterion=CRITERION_6, status=200
    )
    expect(
        admin_workspaces.json()["total"] == 0,
        CRITERION_6,
        "an account administrator only lists the workspaces they belong to",
    )

    # Each workspace list holds only the caller's own workspaces.
    mine = await api(
        client, "GET", "/api/workspaces", actor=team.owner, criterion=CRITERION_6, status=200
    )
    expect(
        [item["id"] for item in mine.json()["items"]] == [team.workspace_id],
        CRITERION_6,
        "the team only lists its own workspace",
    )
    theirs = await api(
        client, "GET", "/api/workspaces", actor=outsider, criterion=CRITERION_6, status=200
    )
    expect(
        [item["id"] for item in theirs.json()["items"]] == [other_workspace_id],
        CRITERION_6,
        "the other team only lists its own workspace",
    )
