"""Issue #2 - tasks, subtasks, assignments, dependencies and attachments."""

from __future__ import annotations

import pytest


async def test_create_task_defaults_to_todo(client, workspace_with_project):
    fixture = await workspace_with_project()
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={
            "title": "Design the board API",
            "description": "Group tasks by stage",
            "priority": "high",
            "estimate_hours": 6.0,
            "start_date": "2026-01-06T00:00:00Z",
            "due_date": "2026-01-10T17:00:00Z",
            "milestone_id": fixture.milestone["id"],
            "assignee_ids": [fixture.ada["id"], fixture.grace["id"]],
        },
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "todo"
    assert body["priority"] == "high"
    assert body["estimate_hours"] == 6.0
    assert body["milestone_title"] == "Beta"
    assert body["logged_hours"] == 0.0
    assert body["is_overdue"] is False
    assert body["has_blocker"] is False
    assert {a["id"] for a in body["assignees"]} == {fixture.ada["id"], fixture.grace["id"]}


async def test_status_is_rejected_on_create_and_update(client, workspace_with_project):
    fixture = await workspace_with_project()
    create = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={"title": "Design the board API", "status": "in_progress"},
        headers=fixture.owner["headers"],
    )
    assert create.status_code == 400
    error = create.json()["error"]
    assert error["code"] == "validation_error"
    assert error["fields"][0]["field"] == "status"
    assert "PATCH /api/tasks/{id}/status" in error["fields"][0]["message"]

    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API"},
            headers=fixture.owner["headers"],
        )
    ).json()
    update = await client.patch(
        f"/api/tasks/{task['id']}", json={"status": "completed"}, headers=fixture.owner["headers"]
    )
    assert update.status_code == 400
    assert update.json()["error"]["fields"][0]["field"] == "status"


@pytest.mark.parametrize(
    "payload,field",
    [
        ({"title": "Task", "priority": "urgent"}, "priority"),
        ({"title": "Task", "estimate_hours": -2}, "estimate_hours"),
        ({"description": "no title"}, "title"),
        ({"title": "   "}, "title"),
    ],
)
async def test_invalid_task_input_returns_field_level_400(client, workspace_with_project, payload, field):
    fixture = await workspace_with_project()
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in [entry["field"] for entry in error["fields"]]


async def test_subtask_nesting_and_inherited_milestone(client, workspace_with_project):
    fixture = await workspace_with_project()
    parent = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API", "milestone_id": fixture.milestone["id"]},
            headers=fixture.owner["headers"],
        )
    ).json()
    subtask = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Write the OpenAPI schema", "parent_task_id": parent["id"]},
            headers=fixture.owner["headers"],
        )
    ).json()
    assert subtask["parent_task_id"] == parent["id"]
    assert subtask["milestone_id"] == fixture.milestone["id"]

    detail = await client.get(f"/api/tasks/{parent['id']}", headers=fixture.owner["headers"])
    assert [sub["title"] for sub in detail.json()["subtasks"]] == ["Write the OpenAPI schema"]

    nested = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={"title": "Too deep", "parent_task_id": subtask["id"]},
        headers=fixture.owner["headers"],
    )
    assert nested.status_code == 400
    assert nested.json()["error"]["fields"][0]["field"] == "parent_task_id"


async def test_subtask_cannot_cross_projects(client, workspace_with_project):
    fixture = await workspace_with_project()
    other_project = (
        await client.post(
            f"/api/workspaces/{fixture.workspace['id']}/projects",
            json={"name": "Other"},
            headers=fixture.owner["headers"],
        )
    ).json()
    parent = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Parent"},
            headers=fixture.owner["headers"],
        )
    ).json()
    response = await client.post(
        f"/api/projects/{other_project['id']}/tasks",
        json={"title": "Child", "parent_task_id": parent["id"]},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "parent_task_id"


async def test_milestone_from_another_project_is_rejected(client, workspace_with_project):
    fixture = await workspace_with_project()
    other_project = (
        await client.post(
            f"/api/workspaces/{fixture.workspace['id']}/projects",
            json={"name": "Other"},
            headers=fixture.owner["headers"],
        )
    ).json()
    other_milestone = (
        await client.post(
            f"/api/projects/{other_project['id']}/milestones",
            json={"title": "Other milestone", "target_date": "2026-05-01T00:00:00Z"},
            headers=fixture.owner["headers"],
        )
    ).json()
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={"title": "Task", "milestone_id": other_milestone["id"]},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "milestone_id"
    assert response.json()["error"]["fields"][0]["message"] == "milestone does not belong to this project"


async def test_assignees_must_be_workspace_members(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    outsider = await make_user("outsider@example.com")
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={"title": "Task", "assignee_ids": [outsider["id"]]},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "assignee_ids"


async def test_patch_updates_fields_and_replaces_assignees(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API", "assignee_ids": [fixture.ada["id"]]},
            headers=fixture.owner["headers"],
        )
    ).json()
    updated = await client.patch(
        f"/api/tasks/{task['id']}",
        json={
            "priority": "critical",
            "estimate_hours": 8.5,
            "due_date": "2026-02-01T12:00:00Z",
            "description": "Updated description",
            "assignee_ids": [fixture.grace["id"]],
        },
        headers=fixture.owner["headers"],
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["priority"] == "critical"
    assert body["estimate_hours"] == 8.5
    assert body["description"] == "Updated description"
    assert [a["id"] for a in body["assignees"]] == [fixture.grace["id"]]
    assert body["status"] == "todo"


async def test_dependencies_link_and_cycle_rejection(client, workspace_with_project):
    fixture = await workspace_with_project()
    first = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Define the data model"},
            headers=fixture.owner["headers"],
        )
    ).json()
    second = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API"},
            headers=fixture.owner["headers"],
        )
    ).json()

    linked = await client.post(
        f"/api/tasks/{second['id']}/dependencies",
        json={"depends_on_task_id": first["id"]},
        headers=fixture.owner["headers"],
    )
    assert linked.status_code == 201, linked.text
    assert [item["id"] for item in linked.json()["prerequisites"]] == [first["id"]]

    first_detail = await client.get(f"/api/tasks/{first['id']}", headers=fixture.owner["headers"])
    assert [item["id"] for item in first_detail.json()["dependents"]] == [second["id"]]

    self_dependency = await client.post(
        f"/api/tasks/{first['id']}/dependencies",
        json={"depends_on_task_id": first["id"]},
        headers=fixture.owner["headers"],
    )
    assert self_dependency.status_code == 400
    assert self_dependency.json()["error"]["fields"][0]["field"] == "depends_on_task_id"

    cycle = await client.post(
        f"/api/tasks/{first['id']}/dependencies",
        json={"depends_on_task_id": second["id"]},
        headers=fixture.owner["headers"],
    )
    assert cycle.status_code == 400
    assert "cycle" in cycle.json()["error"]["fields"][0]["message"]


async def test_dependency_across_projects_is_rejected(client, workspace_with_project):
    fixture = await workspace_with_project()
    other_project = (
        await client.post(
            f"/api/workspaces/{fixture.workspace['id']}/projects",
            json={"name": "Other"},
            headers=fixture.owner["headers"],
        )
    ).json()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Task"},
            headers=fixture.owner["headers"],
        )
    ).json()
    other_task = (
        await client.post(
            f"/api/projects/{other_project['id']}/tasks",
            json={"title": "Other task"},
            headers=fixture.owner["headers"],
        )
    ).json()
    response = await client.post(
        f"/api/tasks/{task['id']}/dependencies",
        json={"depends_on_task_id": other_task["id"]},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 400


async def test_attachment_upload_metadata_and_download(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API"},
            headers=fixture.owner["headers"],
        )
    ).json()
    payload = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    upload = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("board.png", payload, "image/png")},
        headers=fixture.owner["headers"],
    )
    assert upload.status_code == 201, upload.text
    attachment = upload.json()
    assert attachment["filename"] == "board.png"
    assert attachment["content_type"] == "image/png"
    assert attachment["size_bytes"] == len(payload)
    assert attachment["uploaded_by"] == fixture.owner["id"]

    listing = await client.get(f"/api/tasks/{task['id']}/attachments", headers=fixture.owner["headers"])
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == attachment["id"]

    detail = await client.get(f"/api/tasks/{task['id']}", headers=fixture.owner["headers"])
    assert detail.json()["attachments"][0]["filename"] == "board.png"

    content = await client.get(f"/api/attachments/{attachment['id']}/content", headers=fixture.owner["headers"])
    assert content.status_code == 200
    assert content.content == payload
    assert content.headers["content-type"] == "image/png"


async def test_attachment_over_the_size_limit_returns_413(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Design the board API"},
            headers=fixture.owner["headers"],
        )
    ).json()
    response = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("big.bin", b"x" * 5000, "application/octet-stream")},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_deleting_a_parent_task_removes_its_subtasks(client, workspace_with_project):
    fixture = await workspace_with_project()
    parent = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Parent"},
            headers=fixture.owner["headers"],
        )
    ).json()
    child = (
        await client.post(
            f"/api/projects/{fixture.project['id']}/tasks",
            json={"title": "Child", "parent_task_id": parent["id"]},
            headers=fixture.owner["headers"],
        )
    ).json()
    deleted = await client.delete(f"/api/tasks/{parent['id']}", headers=fixture.owner["headers"])
    assert deleted.status_code == 204
    assert (await client.get(f"/api/tasks/{parent['id']}", headers=fixture.owner["headers"])).status_code == 404
    assert (await client.get(f"/api/tasks/{child['id']}", headers=fixture.owner["headers"])).status_code == 404
