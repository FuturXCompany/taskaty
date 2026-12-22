"""Issue #1 - Kanban stages, list/timeline views and status-change notifications."""

from __future__ import annotations

from sqlalchemy import select

from app.models import TaskStatusChange


async def _create_task(client, fixture, **overrides):
    payload = {"title": "Design the board API"}
    payload.update(overrides)
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_status_transitions_are_recorded(client, workspace_with_project, db):
    fixture = await workspace_with_project()
    task = await _create_task(client, fixture)
    assert task["status"] == "todo"

    for status in ("in_progress", "under_review", "completed"):
        response = await client.patch(
            f"/api/tasks/{task['id']}/status",
            json={"status": status, "note": f"moved to {status}"},
            headers=fixture.owner["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == status

    completed = await client.get(f"/api/tasks/{task['id']}", headers=fixture.owner["headers"])
    body = completed.json()
    assert body["completed_at"] is not None
    assert body["completed_by"] == fixture.owner["id"]

    db.rollback()
    changes = db.scalars(
        select(TaskStatusChange).where(TaskStatusChange.task_id == __import__("uuid").UUID(task["id"]))
    ).all()
    assert [(c.from_status, c.to_status) for c in changes] == [
        ("todo", "in_progress"),
        ("in_progress", "under_review"),
        ("under_review", "completed"),
    ]
    assert all(c.changed_by is not None for c in changes)


async def test_unknown_status_returns_400(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _create_task(client, fixture)
    response = await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "blocked"}, headers=fixture.owner["headers"]
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "status"


async def test_moving_to_under_review_notifies_assignees_and_managers(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _create_task(client, fixture, assignee_ids=[fixture.ada["id"], fixture.grace["id"]])

    response = await client.patch(
        f"/api/tasks/{task['id']}/status",
        json={"status": "under_review"},
        headers=fixture.ada["headers"],
    )
    assert response.status_code == 200

    grace_notifications = (
        await client.get("/api/notifications", headers=fixture.grace["headers"])
    ).json()
    assert grace_notifications["total"] == 1
    assert grace_notifications["items"][0]["type"] == "review_requested"
    assert grace_notifications["items"][0]["task_id"] == task["id"]

    owner_notifications = (
        await client.get("/api/notifications", headers=fixture.owner["headers"])
    ).json()
    assert owner_notifications["total"] == 1

    ada_notifications = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()
    assert ada_notifications["total"] == 0


async def test_completed_then_reopened_clears_the_completion_timestamp(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _create_task(client, fixture)
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )
    reopened = await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "in_progress"}, headers=fixture.owner["headers"]
    )
    assert reopened.json()["completed_at"] is None
    assert reopened.json()["completed_by"] is None


async def test_board_returns_four_columns_in_order(client, workspace_with_project):
    fixture = await workspace_with_project()
    todo = await _create_task(client, fixture, title="To do task")
    in_progress = await _create_task(client, fixture, title="In progress task")
    await client.patch(
        f"/api/tasks/{in_progress['id']}/status", json={"status": "in_progress"}, headers=fixture.owner["headers"]
    )
    parent = await _create_task(client, fixture, title="Parent task")
    await client.post(
        f"/api/projects/{fixture.project['id']}/tasks",
        json={"title": "Subtask", "parent_task_id": parent["id"]},
        headers=fixture.owner["headers"],
    )

    board = await client.get(f"/api/projects/{fixture.project['id']}/board", headers=fixture.owner["headers"])
    assert board.status_code == 200
    body = board.json()
    assert [column["status"] for column in body["columns"]] == [
        "todo",
        "in_progress",
        "under_review",
        "completed",
    ]
    assert [column["title"] for column in body["columns"]] == [
        "To Do",
        "In Progress",
        "Under Review",
        "Completed",
    ]
    todo_column = body["columns"][0]
    assert todo_column["count"] == 2
    assert {card["title"] for card in todo_column["tasks"]} == {"To do task", "Parent task"}
    parent_card = next(card for card in todo_column["tasks"] if card["id"] == parent["id"])
    assert parent_card["subtask_count"] == 1
    assert parent_card["subtasks"][0]["title"] == "Subtask"
    assert body["columns"][1]["count"] == 1
    assert body["columns"][2]["count"] == 0
    assert body["columns"][3]["count"] == 0
    assert todo["id"]


async def test_list_view_sorts_by_due_date_priority_and_status(client, workspace_with_project):
    fixture = await workspace_with_project()
    late = await _create_task(client, fixture, title="Late", due_date="2026-03-01T00:00:00Z", priority="low")
    early = await _create_task(client, fixture, title="Early", due_date="2026-01-01T00:00:00Z", priority="critical")
    undated = await _create_task(client, fixture, title="Undated", priority="medium")

    listing = await client.get(
        f"/api/projects/{fixture.project['id']}/tasks?view=list&sort=due_date&order=asc",
        headers=fixture.owner["headers"],
    )
    assert listing.status_code == 200
    assert [card["title"] for card in listing.json()["items"]] == ["Early", "Late", "Undated"]
    assert listing.json()["total"] == 3

    by_priority = await client.get(
        f"/api/projects/{fixture.project['id']}/tasks?sort=priority&order=desc",
        headers=fixture.owner["headers"],
    )
    assert [card["title"] for card in by_priority.json()["items"]] == ["Early", "Undated", "Late"]

    await client.patch(
        f"/api/tasks/{late['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )
    by_status = await client.get(
        f"/api/projects/{fixture.project['id']}/tasks?sort=status&order=asc",
        headers=fixture.owner["headers"],
    )
    assert [card["title"] for card in by_status.json()["items"]] == ["Early", "Undated", "Late"]
    assert early["id"] and undated["id"]


async def test_timeline_view_returns_start_and_due_dates(client, workspace_with_project):
    fixture = await workspace_with_project()
    await _create_task(
        client,
        fixture,
        title="Timeline task",
        start_date="2026-01-06T00:00:00Z",
        due_date="2026-01-10T17:00:00Z",
    )
    response = await client.get(
        f"/api/projects/{fixture.project['id']}/tasks?view=timeline", headers=fixture.owner["headers"]
    )
    assert response.status_code == 200
    card = response.json()["items"][0]
    assert card["start_date"] == "2026-01-06T00:00:00Z"
    assert card["due_date"] == "2026-01-10T17:00:00Z"


async def test_unknown_view_or_sort_returns_400(client, workspace_with_project):
    fixture = await workspace_with_project()
    for query in ("view=grid", "sort=title", "order=sideways"):
        response = await client.get(
            f"/api/projects/{fixture.project['id']}/tasks?{query}", headers=fixture.owner["headers"]
        )
        assert response.status_code == 400, query


async def test_notifications_are_newest_first_and_can_be_marked_read(client, workspace_with_project):
    fixture = await workspace_with_project()
    first = await _create_task(client, fixture, title="First", assignee_ids=[fixture.ada["id"]])
    second = await _create_task(client, fixture, title="Second", assignee_ids=[fixture.ada["id"]])
    for task in (first, second):
        await client.patch(
            f"/api/tasks/{task['id']}/status",
            json={"status": "under_review"},
            headers=fixture.owner["headers"],
        )

    listing = await client.get("/api/notifications", headers=fixture.ada["headers"])
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert body["unread_count"] == 2
    assert body["items"][0]["title"] == "Review requested: Second"
    assert body["items"][1]["title"] == "Review requested: First"

    notification_id = body["items"][0]["id"]
    marked = await client.post(f"/api/notifications/{notification_id}/read", headers=fixture.ada["headers"])
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None

    again = await client.post(f"/api/notifications/{notification_id}/read", headers=fixture.ada["headers"])
    assert again.status_code == 200
    assert again.json()["read_at"] == marked.json()["read_at"]

    unread = await client.get("/api/notifications?unread_only=true", headers=fixture.ada["headers"])
    assert unread.json()["total"] == 1
    assert unread.json()["unread_count"] == 1

    read_all = await client.post("/api/notifications/read-all", headers=fixture.ada["headers"])
    assert read_all.json()["updated"] == 1


async def test_another_users_notification_returns_404(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _create_task(client, fixture, assignee_ids=[fixture.ada["id"]])
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=fixture.owner["headers"]
    )
    notification = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()["items"][0]
    response = await client.post(
        f"/api/notifications/{notification['id']}/read", headers=fixture.grace["headers"]
    )
    assert response.status_code == 404
