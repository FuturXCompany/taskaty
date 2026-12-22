from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import TaskAssignee, Timer


async def test_create_workspace_makes_the_caller_owner(client, make_user):
    actor = await make_user()
    response = await client.post(
        "/api/workspaces", json={"name": "Platform", "description": "Core team"}, headers=actor.headers
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Platform"
    assert body["description"] == "Core team"
    assert body["role"] == "owner"
    assert body["owner_id"] == actor.id
    assert body["member_count"] == 1
    assert body["project_count"] == 0


async def test_create_workspace_rejects_an_empty_name(client, make_user):
    actor = await make_user()
    response = await client.post("/api/workspaces", json={"name": "   "}, headers=actor.headers)
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "name"


async def test_list_workspaces_only_returns_the_callers_memberships(client, make_user):
    owner = await make_user("owner@example.com", "Olive Owner")
    other = await make_user("other@example.com", "Oscar Other")
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    mine = await client.post("/api/workspaces", json={"name": "Mine"}, headers=owner.headers)
    await client.post("/api/workspaces", json={"name": "Theirs"}, headers=other.headers)

    response = await client.get("/api/workspaces", headers=owner.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [mine.json()["id"]]

    admin_response = await client.get("/api/workspaces", headers=admin.headers)
    assert admin_response.json()["total"] == 0


async def test_workspace_list_is_paginated(client, make_user):
    actor = await make_user()
    for index in range(3):
        await client.post(
            "/api/workspaces", json={"name": f"Workspace {index}"}, headers=actor.headers
        )
    response = await client.get(
        "/api/workspaces", params={"limit": 2, "offset": 1}, headers=actor.headers
    )
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 2
    assert body["offset"] == 1
    assert len(body["items"]) == 2

    bad = await client.get("/api/workspaces", params={"limit": 500}, headers=actor.headers)
    assert bad.status_code == 400


async def test_non_member_gets_403_and_unknown_workspace_gets_404(client, make_user):
    owner = await make_user("owner@example.com", "Olive Owner")
    outsider = await make_user("outsider@example.com", "Otto Outsider")
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    workspace = await client.post(
        "/api/workspaces", json={"name": "Platform"}, headers=owner.headers
    )
    workspace_id = workspace.json()["id"]

    for actor in (outsider, admin):
        response = await client.get(f"/api/workspaces/{workspace_id}", headers=actor.headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    missing = await client.get(f"/api/workspaces/{uuid.uuid4()}", headers=owner.headers)
    assert missing.status_code == 404

    malformed = await client.get("/api/workspaces/not-a-uuid", headers=owner.headers)
    assert malformed.status_code == 404


async def test_member_cannot_update_the_workspace(client, workspace_with_project):
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.patch(
        f"/api/workspaces/{workspace_id}", json={"name": "Renamed"}, headers=member.headers
    )
    assert response.status_code == 403


async def test_manager_can_update_the_workspace(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    manager = await make_user("manager@example.com", "Manny Manager")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": manager.email, "role": "manager"},
        headers=owner.headers,
    )
    response = await client.patch(
        f"/api/workspaces/{workspace_id}", json={"name": "Renamed"}, headers=manager.headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Renamed"


async def test_only_an_owner_can_delete_the_workspace(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    manager = await make_user("manager@example.com", "Manny Manager")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": manager.email, "role": "manager"},
        headers=owner.headers,
    )

    for actor in (member, manager):
        response = await client.delete(f"/api/workspaces/{workspace_id}", headers=actor.headers)
        assert response.status_code == 403

    deleted = await client.delete(f"/api/workspaces/{workspace_id}", headers=owner.headers)
    assert deleted.status_code == 204
    assert deleted.content == b""

    gone = await client.get(f"/api/workspaces/{workspace_id}", headers=owner.headers)
    assert gone.status_code == 404


async def test_invite_and_list_members(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.get(f"/api/workspaces/{workspace_id}/members", headers=owner.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    roles = {item["email"]: item["role"] for item in body["items"]}
    assert roles == {"owner@example.com": "owner", "member@example.com": "member"}
    assert body["items"][0]["joined_at"].endswith("Z")


async def test_invite_unknown_email_returns_404(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": "nobody@example.com", "role": "member"},
        headers=owner.headers,
    )
    assert response.status_code == 404


async def test_invite_existing_member_returns_409(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": "member@example.com", "role": "manager"},
        headers=owner.headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_member_cannot_invite(client, workspace_with_project, make_user):
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    newcomer = await make_user("new@example.com", "Nina New")
    response = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": newcomer.email, "role": "member"},
        headers=member.headers,
    )
    assert response.status_code == 403


async def test_manager_cannot_grant_the_owner_role(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    manager = await make_user("manager@example.com", "Manny Manager")
    newcomer = await make_user("new@example.com", "Nina New")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": manager.email, "role": "manager"},
        headers=owner.headers,
    )
    response = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": newcomer.email, "role": "owner"},
        headers=manager.headers,
    )
    assert response.status_code == 403


async def test_manager_can_invite_and_remove_a_member(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    manager = await make_user("manager@example.com", "Manny Manager")
    newcomer = await make_user("new@example.com", "Nina New")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": manager.email, "role": "manager"},
        headers=owner.headers,
    )
    invited = await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": newcomer.email, "role": "member"},
        headers=manager.headers,
    )
    assert invited.status_code == 201, invited.text
    assert invited.json()["role"] == "member"

    removed = await client.delete(
        f"/api/workspaces/{workspace_id}/members/{newcomer.id}", headers=manager.headers
    )
    assert removed.status_code == 204


async def test_manager_cannot_change_or_remove_an_owner(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    manager = await make_user("manager@example.com", "Manny Manager")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": manager.email, "role": "manager"},
        headers=owner.headers,
    )
    demote = await client.patch(
        f"/api/workspaces/{workspace_id}/members/{owner.id}",
        json={"role": "member"},
        headers=manager.headers,
    )
    assert demote.status_code == 403

    remove = await client.delete(
        f"/api/workspaces/{workspace_id}/members/{owner.id}", headers=manager.headers
    )
    assert remove.status_code == 403


async def test_last_owner_cannot_be_demoted(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.patch(
        f"/api/workspaces/{workspace_id}/members/{owner.id}",
        json={"role": "manager"},
        headers=owner.headers,
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "conflict"
    assert error["message"] == "A workspace must keep at least one owner"


async def test_last_owner_cannot_be_removed(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    response = await client.delete(
        f"/api/workspaces/{workspace_id}/members/{owner.id}", headers=owner.headers
    )
    assert response.status_code == 409
    assert response.json()["error"]["message"] == "A workspace must keep at least one owner"


async def test_an_owner_can_demote_a_second_owner(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    second = await make_user("second@example.com", "Sofia Second")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": second.email, "role": "owner"},
        headers=owner.headers,
    )
    response = await client.patch(
        f"/api/workspaces/{workspace_id}/members/{second.id}",
        json={"role": "manager"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "manager"


async def test_removing_a_member_clears_assignments_and_stops_timers(
    client, workspace_with_project, make_task, db
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]

    task = await make_task(project_id, owner, title="Ship the beta", assignee_ids=[member.id])
    started = await client.post(
        f"/api/tasks/{task['id']}/timer/start", headers=member.headers
    )
    assert started.status_code == 201, started.text

    removed = await client.delete(
        f"/api/workspaces/{workspace_id}/members/{member.id}", headers=owner.headers
    )
    assert removed.status_code == 204

    db.expire_all()
    assert db.scalars(select(TaskAssignee).where(TaskAssignee.user_id == uuid.UUID(member.id))).all() == []
    timers = db.scalars(select(Timer).where(Timer.user_id == uuid.UUID(member.id))).all()
    assert timers and all(timer.stopped_at is not None for timer in timers)

    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert detail.json()["assignees"] == []

    denied = await client.get(f"/api/workspaces/{workspace_id}", headers=member.headers)
    assert denied.status_code == 403


async def test_project_and_milestone_crud(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]

    created = await client.post(
        f"/api/workspaces/{workspace_id}/projects",
        json={"name": "Mobile app", "description": "iOS and Android", "target_deadline": "2026-09-01T00:00:00Z"},
        headers=owner.headers,
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["name"] == "Mobile app"
    assert project["target_deadline"] == "2026-09-01T00:00:00Z"
    assert project["milestones"] == []
    assert project["task_count"] == 0

    listed = await client.get(f"/api/workspaces/{workspace_id}/projects", headers=owner.headers)
    assert listed.json()["total"] == 2

    fetched = await client.get(f"/api/projects/{project['id']}", headers=owner.headers)
    assert fetched.status_code == 200

    updated = await client.patch(
        f"/api/projects/{project['id']}", json={"name": "Mobile app v2"}, headers=owner.headers
    )
    assert updated.json()["name"] == "Mobile app v2"

    milestone = await client.post(
        f"/api/projects/{project['id']}/milestones",
        json={"title": "Launch", "target_date": "2026-08-01T00:00:00Z"},
        headers=owner.headers,
    )
    assert milestone.status_code == 201, milestone.text
    milestone_id = milestone.json()["id"]
    assert milestone.json()["task_count"] == 0

    renamed = await client.patch(
        f"/api/milestones/{milestone_id}", json={"title": "Public launch"}, headers=owner.headers
    )
    assert renamed.json()["title"] == "Public launch"

    milestones = await client.get(
        f"/api/projects/{project['id']}/milestones", headers=owner.headers
    )
    assert milestones.json()["total"] == 1

    deleted_milestone = await client.delete(
        f"/api/milestones/{milestone_id}", headers=owner.headers
    )
    assert deleted_milestone.status_code == 204

    deleted = await client.delete(f"/api/projects/{project['id']}", headers=owner.headers)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}", headers=owner.headers)).status_code == 404


async def test_milestones_are_ordered_by_target_date(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]

    # The fixture already created "Beta" for 2026-06-30; these two are created out of
    # order so the response order can only come from the sort.
    for title, target_date in (
        ("Launch", "2026-09-01T00:00:00Z"),
        ("Alpha", "2026-03-01T00:00:00Z"),
    ):
        created = await client.post(
            f"/api/projects/{project_id}/milestones",
            json={"title": title, "target_date": target_date},
            headers=owner.headers,
        )
        assert created.status_code == 201, created.text

    listed = await client.get(f"/api/projects/{project_id}/milestones", headers=owner.headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 3
    assert [item["title"] for item in body["items"]] == ["Alpha", "Beta", "Launch"]
    assert [item["target_date"] for item in body["items"]] == [
        "2026-03-01T00:00:00Z",
        "2026-06-30T00:00:00Z",
        "2026-09-01T00:00:00Z",
    ]

    embedded = await client.get(f"/api/projects/{project_id}", headers=owner.headers)
    assert [item["title"] for item in embedded.json()["milestones"]] == [
        "Alpha",
        "Beta",
        "Launch",
    ]


async def test_milestones_with_the_same_target_date_keep_creation_order(
    client, workspace_with_project
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    for title in ("First", "Second"):
        created = await client.post(
            f"/api/projects/{project_id}/milestones",
            json={"title": title, "target_date": "2026-05-01T00:00:00Z"},
            headers=owner.headers,
        )
        assert created.status_code == 201, created.text

    listed = await client.get(f"/api/projects/{project_id}/milestones", headers=owner.headers)
    titles = [item["title"] for item in listed.json()["items"]]
    assert titles == ["First", "Second", "Beta"]


async def test_member_cannot_create_projects_or_milestones(client, workspace_with_project):
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]

    project = await client.post(
        f"/api/workspaces/{workspace_id}/projects", json={"name": "Nope"}, headers=member.headers
    )
    assert project.status_code == 403

    milestone = await client.post(
        f"/api/projects/{project_id}/milestones",
        json={"title": "Nope", "target_date": "2026-08-01T00:00:00Z"},
        headers=member.headers,
    )
    assert milestone.status_code == 403


async def test_global_project_manager_acts_as_a_workspace_manager(
    client, workspace_with_project, make_user
):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]
    planner = await make_user("planner@example.com", "Pat Planner", role="project_manager")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": planner.email, "role": "member"},
        headers=owner.headers,
    )

    workspace = await client.get(f"/api/workspaces/{workspace_id}", headers=planner.headers)
    assert workspace.json()["role"] == "manager"

    created = await client.post(
        f"/api/workspaces/{workspace_id}/projects", json={"name": "Planner project"}, headers=planner.headers
    )
    assert created.status_code == 201, created.text

    analytics = await client.get(
        f"/api/projects/{project_id}/analytics/workload", headers=planner.headers
    )
    assert analytics.status_code == 200


async def test_plain_member_cannot_read_analytics(client, workspace_with_project):
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    for path in (
        f"/api/projects/{project_id}/analytics/workload",
        f"/api/projects/{project_id}/analytics/velocity",
        f"/api/projects/{project_id}/analytics/milestones",
        f"/api/projects/{project_id}/reports/status",
    ):
        response = await client.get(path, headers=member.headers)
        assert response.status_code == 403, path
