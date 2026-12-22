"""Issue #3 - workspaces, projects, milestones and member invitations."""

from __future__ import annotations


async def test_create_workspace_makes_caller_owner(client, make_user):
    user = await make_user("ada@example.com")
    response = await client.post(
        "/api/workspaces", json={"name": "Platform", "description": "Core work"}, headers=user["headers"]
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["role"] == "owner"
    assert body["member_count"] == 1
    assert body["project_count"] == 0
    assert body["owner_id"] == user["id"]


async def test_list_workspaces_only_returns_memberships(client, make_user):
    ada = await make_user("ada@example.com")
    grace = await make_user("grace@example.com")
    await client.post("/api/workspaces", json={"name": "Platform"}, headers=ada["headers"])
    await client.post("/api/workspaces", json={"name": "Growth"}, headers=grace["headers"])

    listing = await client.get("/api/workspaces", headers=ada["headers"])
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1
    assert [item["name"] for item in body["items"]] == ["Platform"]


async def test_admin_does_not_see_workspaces_they_do_not_belong_to(client, make_user):
    admin = await make_user("admin@example.com", role="admin")
    ada = await make_user("ada@example.com")
    workspace = (await client.post("/api/workspaces", json={"name": "Platform"}, headers=ada["headers"])).json()

    listing = await client.get("/api/workspaces", headers=admin["headers"])
    assert listing.json()["total"] == 0
    denied = await client.get(f"/api/workspaces/{workspace['id']}", headers=admin["headers"])
    assert denied.status_code == 403


async def test_invite_member_and_duplicate_conflict(client, make_user):
    owner = await make_user("owner@example.com")
    ada = await make_user("ada@example.com")
    workspace = (await client.post("/api/workspaces", json={"name": "Platform"}, headers=owner["headers"])).json()

    invited = await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "ada@example.com", "role": "member"},
        headers=owner["headers"],
    )
    assert invited.status_code == 201, invited.text
    assert invited.json()["role"] == "member"
    assert invited.json()["user_id"] == ada["id"]

    duplicate = await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "ada@example.com", "role": "manager"},
        headers=owner["headers"],
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    unknown = await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "nobody@example.com", "role": "member"},
        headers=owner["headers"],
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["message"] == "No Taskaty account uses that email address"


async def test_membership_isolation_returns_403(client, make_user, workspace_with_project):
    fixture = await workspace_with_project()
    outsider = await make_user("outsider@example.com")

    for path in (
        f"/api/workspaces/{fixture.workspace['id']}",
        f"/api/workspaces/{fixture.workspace['id']}/members",
        f"/api/workspaces/{fixture.workspace['id']}/projects",
        f"/api/projects/{fixture.project['id']}",
        f"/api/projects/{fixture.project['id']}/milestones",
        f"/api/projects/{fixture.project['id']}/board",
    ):
        response = await client.get(path, headers=outsider["headers"])
        assert response.status_code == 403, path

    write = await client.post(
        f"/api/workspaces/{fixture.workspace['id']}/projects",
        json={"name": "Sneaky"},
        headers=outsider["headers"],
    )
    assert write.status_code == 403


async def test_unknown_workspace_returns_404(client, make_user):
    user = await make_user("ada@example.com")
    response = await client.get(
        "/api/workspaces/00000000-0000-4000-8000-000000000000", headers=user["headers"]
    )
    assert response.status_code == 404


async def test_plain_member_cannot_manage_projects_or_members(client, workspace_with_project):
    fixture = await workspace_with_project()
    ada = fixture.ada

    create_project = await client.post(
        f"/api/workspaces/{fixture.workspace['id']}/projects",
        json={"name": "Nope"},
        headers=ada["headers"],
    )
    assert create_project.status_code == 403

    invite = await client.post(
        f"/api/workspaces/{fixture.workspace['id']}/members",
        json={"email": "grace@example.com", "role": "member"},
        headers=ada["headers"],
    )
    assert invite.status_code == 403

    delete_workspace = await client.delete(
        f"/api/workspaces/{fixture.workspace['id']}", headers=ada["headers"]
    )
    assert delete_workspace.status_code == 403


async def test_global_project_manager_is_promoted_to_workspace_manager(client, make_user):
    owner = await make_user("owner@example.com")
    promoted = await make_user("pm@example.com", role="project_manager")
    workspace = (await client.post("/api/workspaces", json={"name": "Platform"}, headers=owner["headers"])).json()
    await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "pm@example.com", "role": "member"},
        headers=owner["headers"],
    )

    listing = await client.get("/api/workspaces", headers=promoted["headers"])
    assert listing.json()["items"][0]["role"] == "manager"

    created = await client.post(
        f"/api/workspaces/{workspace['id']}/projects",
        json={"name": "Q1 Platform"},
        headers=promoted["headers"],
    )
    assert created.status_code == 201, created.text


async def test_manager_cannot_grant_owner_role(client, make_user):
    owner = await make_user("owner@example.com")
    manager = await make_user("manager@example.com")
    await make_user("ada@example.com")
    workspace = (await client.post("/api/workspaces", json={"name": "Platform"}, headers=owner["headers"])).json()
    await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "manager@example.com", "role": "manager"},
        headers=owner["headers"],
    )
    response = await client.post(
        f"/api/workspaces/{workspace['id']}/members",
        json={"email": "ada@example.com", "role": "owner"},
        headers=manager["headers"],
    )
    assert response.status_code == 403


async def test_last_owner_protection_on_patch_and_delete(client, make_user):
    owner = await make_user("owner@example.com")
    workspace = (await client.post("/api/workspaces", json={"name": "Platform"}, headers=owner["headers"])).json()

    demote = await client.patch(
        f"/api/workspaces/{workspace['id']}/members/{owner['id']}",
        json={"role": "manager"},
        headers=owner["headers"],
    )
    assert demote.status_code == 409
    assert demote.json()["error"]["message"] == "A workspace must keep at least one owner"

    remove = await client.delete(
        f"/api/workspaces/{workspace['id']}/members/{owner['id']}", headers=owner["headers"]
    )
    assert remove.status_code == 409


async def test_removing_a_member_clears_their_assignments(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API", "assignee_ids": [fixture.ada["id"]]},
            headers=fixture.owner["headers"],
        )
    ).json()
    assert [a["id"] for a in task["assignees"]] == [fixture.ada["id"]]

    removed = await client.delete(
        f"/api/workspaces/{fixture.workspace['id']}/members/{fixture.ada['id']}",
        headers=fixture.owner["headers"],
    )
    assert removed.status_code == 204

    detail = await client.get(f"/api/tasks/{task['id']}", headers=fixture.owner["headers"])
    assert detail.json()["assignees"] == []


async def test_project_and_milestone_creation_and_ordering(client, workspace_with_project):
    fixture = await workspace_with_project()
    project_id = fixture.project["id"]

    for title, target in (
        ("Launch", "2026-04-01T00:00:00Z"),
        ("Alpha", "2026-01-15T00:00:00Z"),
        ("Gamma", "2026-06-01T00:00:00Z"),
    ):
        response = await client.post(
            f"/api/projects/{project_id}/milestones",
            json={"title": title, "target_date": target},
            headers=fixture.owner["headers"],
        )
        assert response.status_code == 201, response.text

    listing = await client.get(f"/api/projects/{project_id}/milestones", headers=fixture.owner["headers"])
    assert listing.status_code == 200
    titles = [item["title"] for item in listing.json()["items"]]
    assert titles == ["Alpha", "Beta", "Launch", "Gamma"]

    project = await client.get(f"/api/projects/{project_id}", headers=fixture.owner["headers"])
    assert project.status_code == 200
    body = project.json()
    assert [m["title"] for m in body["milestones"]] == ["Alpha", "Beta", "Launch", "Gamma"]
    assert body["task_count"] == 0
    assert body["completed_task_count"] == 0


async def test_project_list_omits_milestones(client, workspace_with_project):
    fixture = await workspace_with_project()
    listing = await client.get(
        f"/api/workspaces/{fixture.workspace['id']}/projects", headers=fixture.owner["headers"]
    )
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    assert "milestones" not in item
    assert item["name"] == "Q1 Platform"


async def test_deleting_a_milestone_keeps_its_tasks(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API", "milestone_id": fixture.milestone["id"]},
            headers=fixture.owner["headers"],
        )
    ).json()
    assert task["milestone_id"] == fixture.milestone["id"]

    deleted = await client.delete(
        f"/api/milestones/{fixture.milestone['id']}", headers=fixture.owner["headers"]
    )
    assert deleted.status_code == 204

    detail = await client.get(f"/api/tasks/{task['id']}", headers=fixture.owner["headers"])
    assert detail.status_code == 200
    assert detail.json()["milestone_id"] is None
    assert detail.json()["milestone_title"] is None
