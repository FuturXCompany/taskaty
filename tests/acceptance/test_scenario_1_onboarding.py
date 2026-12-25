"""Scenario 1 — workspace and project onboarding.

Sign up a manager and two members, create a workspace, invite both members with their
roles, and create a project with a target deadline and a milestone.
"""

from __future__ import annotations

from support import CRITERION_1, api, expect, onboard_team


async def test_onboarding_creates_a_team_a_workspace_a_project_and_a_milestone(
    client, make_user
):
    team = await onboard_team(client, make_user, criterion=CRITERION_1)

    # The manager holds the project_manager account role, granted through the API.
    me = await api(
        client, "GET", "/api/auth/me", actor=team.owner, criterion=CRITERION_1, status=200
    )
    expect(
        me.json()["role"] == "project_manager",
        CRITERION_1,
        "the workspace owner should hold the project_manager account role",
    )

    # The workspace reports the caller's effective role and counts its members and projects.
    workspace = await api(
        client,
        "GET",
        f"/api/workspaces/{team.workspace_id}",
        actor=team.owner,
        criterion=CRITERION_1,
        status=200,
    )
    body = workspace.json()
    expect(body["name"] == "Platform", CRITERION_1, "the workspace keeps the name it was created with")
    expect(body["role"] == "owner", CRITERION_1, "the creator of a workspace is its owner")
    expect(body["owner_id"] == team.owner.id, CRITERION_1, "the workspace owner is its creator")
    expect(body["member_count"] == 3, CRITERION_1, "the workspace should count its owner and both invitees")
    expect(body["project_count"] == 1, CRITERION_1, "the workspace should count the project it holds")

    # Both invitees are members with the role they were invited with.
    members = await api(
        client,
        "GET",
        f"/api/workspaces/{team.workspace_id}/members",
        actor=team.owner,
        criterion=CRITERION_1,
        status=200,
    )
    roles = {item["email"]: item["role"] for item in members.json()["items"]}
    expect(
        roles
        == {
            "morgan@taskaty.test": "owner",
            "ada@taskaty.test": "member",
            "grace@taskaty.test": "manager",
        },
        CRITERION_1,
        f"the members panel should list every member with its stored role, got {roles}",
    )

    # Each member sees the workspace with their own effective role.
    for actor, role in ((team.member, "member"), (team.manager, "manager")):
        listed = await api(
            client, "GET", "/api/workspaces", actor=actor, criterion=CRITERION_1, status=200
        )
        items = listed.json()["items"]
        expect(
            [item["id"] for item in items] == [team.workspace_id],
            CRITERION_1,
            f"{actor.display_name} should see exactly the workspace they were invited to",
        )
        expect(
            items[0]["role"] == role,
            CRITERION_1,
            f"{actor.display_name} should see their effective workspace role {role}",
        )

    # The project carries its target deadline and embeds the milestone.
    project = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}",
        actor=team.member,
        criterion=CRITERION_1,
        status=200,
    )
    body = project.json()
    expect(body["name"] == "Q1 Platform", CRITERION_1, "the project keeps the name it was created with")
    expect(
        body["target_deadline"] is not None and body["target_deadline"].endswith("Z"),
        CRITERION_1,
        "the project should carry the target deadline it was created with",
    )
    expect(body["task_count"] == 0, CRITERION_1, "a fresh project has no tasks yet")
    expect(
        [item["id"] for item in body["milestones"]] == [team.milestone_id],
        CRITERION_1,
        "the project should embed the milestone created for it",
    )
    expect(
        body["milestones"][0]["title"] == "Beta",
        CRITERION_1,
        "the embedded milestone keeps its title",
    )

    # The milestone list is readable by every member of the workspace.
    milestones = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/milestones",
        actor=team.member,
        criterion=CRITERION_1,
        status=200,
    )
    expect(milestones.json()["total"] == 1, CRITERION_1, "the project should list its one milestone")
    expect(
        milestones.json()["items"][0]["target_date"].endswith("Z"),
        CRITERION_1,
        "a milestone reports its target date in UTC",
    )
