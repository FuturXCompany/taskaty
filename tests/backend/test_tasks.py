from __future__ import annotations

import uuid


async def test_create_task_defaults(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="  Draft the launch plan  ")
    assert task["title"] == "Draft the launch plan"
    assert task["status"] == "todo"
    assert task["priority"] == "medium"
    assert task["is_overdue"] is False
    assert task["logged_hours"] == 0.0
    assert task["estimate_hours"] is None
    assert task["subtasks"] == []
    assert task["prerequisites"] == []
    assert task["dependents"] == []
    assert task["attachments"] == []
    assert task["comment_count"] == 0
    assert task["has_blocker"] is False
    assert task["created_by"] == owner.id
    assert task["created_at"].endswith("Z")


async def test_create_task_rejects_a_status_field(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"title": "Too eager", "status": "completed"},
        headers=owner.headers,
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["fields"][0]["field"] == "status"
    assert error["fields"][0]["message"] == (
        "new tasks always start in todo; use PATCH /api/tasks/{id}/status to move a task"
    )


async def test_update_task_rejects_a_status_field(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.patch(
        f"/api/tasks/{task['id']}", json={"status": "completed"}, headers=owner.headers
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["fields"][0]["field"] == "status"
    assert error["fields"][0]["message"] == "status is changed with PATCH /api/tasks/{id}/status"


async def test_create_task_requires_a_title(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    response = await client.post(
        f"/api/projects/{project_id}/tasks", json={"title": "   "}, headers=owner.headers
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "title"


async def test_create_task_rejects_a_negative_estimate(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"title": "Estimate", "estimate_hours": -1},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "estimate_hours"


async def test_create_task_rejects_an_assignee_outside_the_workspace(
    client, workspace_with_project, make_user
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    outsider = await make_user("outsider@example.com", "Otto Outsider")
    response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"title": "Assign", "assignee_ids": [outsider.id]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "assignee_ids"


async def test_task_supports_multiple_assignees(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]
    second = await make_user("second@example.com", "Sofia Second")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": second.email, "role": "member"},
        headers=owner.headers,
    )

    task = await make_task(
        project_id, owner, title="Pair on the API", assignee_ids=[member.id, second.id]
    )
    assert {item["id"] for item in task["assignees"]} == {member.id, second.id}

    notifications = await client.get("/api/notifications", headers=member.headers)
    assert notifications.json()["total"] == 1
    assert notifications.json()["items"][0]["type"] == "task_assigned"

    updated = await client.patch(
        f"/api/tasks/{task['id']}", json={"assignee_ids": [second.id]}, headers=owner.headers
    )
    assert [item["id"] for item in updated.json()["assignees"]] == [second.id]


async def test_subtask_inherits_the_parent_milestone(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    milestone_id = workspace_with_project["milestone_id"]
    parent = await make_task(project_id, owner, title="Parent", milestone_id=milestone_id)
    child = await make_task(project_id, owner, title="Child", parent_task_id=parent["id"])
    assert child["parent_task_id"] == parent["id"]
    assert child["milestone_id"] == milestone_id
    assert child["milestone_title"] == "Beta"

    detail = await client.get(f"/api/tasks/{parent['id']}", headers=owner.headers)
    assert [item["id"] for item in detail.json()["subtasks"]] == [child["id"]]


async def test_subtask_nesting_is_limited_to_one_level(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    parent = await make_task(project_id, owner, title="Parent")
    child = await make_task(project_id, owner, title="Child", parent_task_id=parent["id"])
    response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"title": "Grandchild", "parent_task_id": child["id"]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["fields"][0]["field"] == "parent_task_id"
    assert error["fields"][0]["message"] == "nesting is limited to one level"


async def test_milestone_must_belong_to_the_tasks_project(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]
    other_project = await client.post(
        f"/api/workspaces/{workspace_id}/projects", json={"name": "Other"}, headers=owner.headers
    )
    other_milestone = await client.post(
        f"/api/projects/{other_project.json()['id']}/milestones",
        json={"title": "Elsewhere", "target_date": "2026-07-01T00:00:00Z"},
        headers=owner.headers,
    )
    response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"title": "Wrong milestone", "milestone_id": other_milestone.json()["id"]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["fields"][0]["field"] == "milestone_id"
    assert error["fields"][0]["message"] == "milestone does not belong to this project"


async def test_dependencies_are_recorded_and_cycles_are_rejected(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    first = await make_task(project_id, owner, title="First")
    second = await make_task(project_id, owner, title="Second")
    third = await make_task(project_id, owner, title="Third")

    linked = await client.post(
        f"/api/tasks/{second['id']}/dependencies",
        json={"depends_on_task_id": first["id"]},
        headers=owner.headers,
    )
    assert linked.status_code == 201, linked.text
    assert [item["id"] for item in linked.json()["prerequisites"]] == [first["id"]]

    upstream = await client.get(f"/api/tasks/{first['id']}", headers=owner.headers)
    assert [item["id"] for item in upstream.json()["dependents"]] == [second["id"]]

    await client.post(
        f"/api/tasks/{third['id']}/dependencies",
        json={"depends_on_task_id": second["id"]},
        headers=owner.headers,
    )
    cycle = await client.post(
        f"/api/tasks/{first['id']}/dependencies",
        json={"depends_on_task_id": third["id"]},
        headers=owner.headers,
    )
    assert cycle.status_code == 400
    error = cycle.json()["error"]
    assert error["fields"][0]["field"] == "depends_on_task_id"
    assert error["fields"][0]["message"] == "this dependency would create a cycle"

    removed = await client.delete(
        f"/api/tasks/{second['id']}/dependencies/{first['id']}", headers=owner.headers
    )
    assert removed.status_code == 200
    assert removed.json()["prerequisites"] == []


async def test_a_task_cannot_depend_on_itself(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(
        f"/api/tasks/{task['id']}/dependencies",
        json={"depends_on_task_id": task["id"]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["message"] == "a task cannot depend on itself"


async def test_dependencies_must_stay_inside_the_project(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]
    other_project = await client.post(
        f"/api/workspaces/{workspace_id}/projects", json={"name": "Other"}, headers=owner.headers
    )
    task = await make_task(project_id, owner, title="Here")
    foreign = await make_task(other_project.json()["id"], owner, title="There")
    response = await client.post(
        f"/api/tasks/{task['id']}/dependencies",
        json={"depends_on_task_id": foreign["id"]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["message"] == (
        "both tasks must belong to the same project"
    )


async def test_deleting_a_task_removes_its_subtasks(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    parent = await make_task(project_id, owner, title="Parent")
    child = await make_task(project_id, owner, title="Child", parent_task_id=parent["id"])

    deleted = await client.delete(f"/api/tasks/{parent['id']}", headers=owner.headers)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/tasks/{parent['id']}", headers=owner.headers)).status_code == 404
    assert (await client.get(f"/api/tasks/{child['id']}", headers=owner.headers)).status_code == 404


async def test_unknown_task_returns_404(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    assert (await client.get(f"/api/tasks/{uuid.uuid4()}", headers=owner.headers)).status_code == 404
    assert (await client.get("/api/tasks/nope", headers=owner.headers)).status_code == 404


async def test_attachment_upload_download_and_delete(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    uploaded = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("spec.txt", b"hello taskaty", "text/plain")},
        headers=owner.headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()
    assert attachment["filename"] == "spec.txt"
    assert attachment["content_type"] == "text/plain"
    assert attachment["size_bytes"] == 13
    assert attachment["task_id"] == task["id"]
    assert attachment["uploaded_by"] == owner.id

    listed = await client.get(f"/api/tasks/{task['id']}/attachments", headers=owner.headers)
    assert listed.json()["total"] == 1

    content = await client.get(
        f"/api/attachments/{attachment['id']}/content", headers=owner.headers
    )
    assert content.status_code == 200
    assert content.content == b"hello taskaty"
    assert content.headers["content-type"].startswith("text/plain")

    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert [item["id"] for item in detail.json()["attachments"]] == [attachment["id"]]

    deleted = await client.delete(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert deleted.status_code == 204
    gone = await client.get(f"/api/attachments/{attachment['id']}", headers=owner.headers)
    assert gone.status_code == 404


async def test_attachment_size_limit_returns_413(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    too_big = b"x" * (1024 * 1024 + 1)
    response = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("big.bin", too_big, "application/octet-stream")},
        headers=owner.headers,
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_empty_attachment_is_rejected(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("empty.txt", b"", "text/plain")},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "file"


async def test_attachment_filenames_are_sanitised(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("../../etc/passwd", b"data", "text/plain")},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["filename"] == "passwd"
