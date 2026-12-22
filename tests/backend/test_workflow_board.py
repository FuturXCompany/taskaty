from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models import TaskStatusChange


async def test_status_transition_records_completion(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Ship it")

    moved = await client.patch(
        f"/api/tasks/{task['id']}/status",
        json={"status": "in_progress", "note": "starting"},
        headers=owner.headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "in_progress"
    assert moved.json()["completed_at"] is None

    completed = await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=owner.headers
    )
    assert completed.json()["status"] == "completed"
    assert completed.json()["completed_at"].endswith("Z")
    assert completed.json()["completed_by"] == owner.id

    reopened = await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "in_progress"}, headers=owner.headers
    )
    assert reopened.json()["completed_at"] is None
    assert reopened.json()["completed_by"] is None


async def test_status_transition_rejects_an_unknown_status(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "done"}, headers=owner.headers
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["fields"][0]["field"] == "status"
    assert "must be one of" in error["fields"][0]["message"]


async def test_a_repeated_status_change_is_still_audited(
    client, workspace_with_project, make_task, db
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Already in progress")
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "in_progress"}, headers=owner.headers
    )

    repeated = await client.patch(
        f"/api/tasks/{task['id']}/status",
        json={"status": "in_progress", "note": "still on it"},
        headers=owner.headers,
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["status"] == "in_progress"

    db.expire_all()
    rows = list(
        db.scalars(
            select(TaskStatusChange)
            .where(TaskStatusChange.task_id == uuid.UUID(task["id"]))
            .order_by(TaskStatusChange.changed_at.asc())
        ).all()
    )
    assert [(row.from_status, row.to_status) for row in rows] == [
        ("todo", "in_progress"),
        ("in_progress", "in_progress"),
    ]
    assert rows[-1].note == "still on it"
    assert rows[-1].changed_by == uuid.UUID(owner.id)


async def test_under_review_notifies_assignees_and_managers(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Needs a look", assignee_ids=[member.id])

    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=owner.headers
    )

    member_feed = await client.get("/api/notifications", headers=member.headers)
    types = [item["type"] for item in member_feed.json()["items"]]
    assert "review_requested" in types

    owner_feed = await client.get("/api/notifications", headers=owner.headers)
    assert all(item["type"] != "review_requested" for item in owner_feed.json()["items"])


async def test_under_review_notifies_a_global_project_manager(
    client, workspace_with_project, make_task, make_user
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
    task = await make_task(project_id, owner, title="Needs a look")

    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=owner.headers
    )

    feed = await client.get("/api/notifications", headers=planner.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert "review_requested" in types


async def test_board_has_four_columns_in_workflow_order(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Board task")
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "in_progress"}, headers=owner.headers
    )

    response = await client.get(f"/api/projects/{project_id}/board", headers=owner.headers)
    assert response.status_code == 200, response.text
    board = response.json()
    assert board["project_id"] == project_id
    assert board["generated_at"].endswith("Z")
    assert [column["status"] for column in board["columns"]] == [
        "todo",
        "in_progress",
        "under_review",
        "completed",
    ]
    assert [column["title"] for column in board["columns"]] == [
        "To Do",
        "In Progress",
        "Under Review",
        "Completed",
    ]
    counts = {column["status"]: column["count"] for column in board["columns"]}
    assert counts == {"todo": 0, "in_progress": 1, "under_review": 0, "completed": 0}
    assert board["columns"][1]["tasks"][0]["id"] == task["id"]


async def test_board_keeps_subtasks_inside_their_parent_card(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    parent = await make_task(project_id, owner, title="Parent")
    child = await make_task(project_id, owner, title="Child", parent_task_id=parent["id"])

    board = await client.get(f"/api/projects/{project_id}/board", headers=owner.headers)
    columns = {column["status"]: column for column in board.json()["columns"]}
    todo = columns["todo"]
    assert todo["count"] == 1
    card = todo["tasks"][0]
    assert card["id"] == parent["id"]
    assert card["subtask_count"] == 1
    assert card["completed_subtask_count"] == 0
    assert [item["id"] for item in card["subtasks"]] == [child["id"]]


async def test_board_filters_by_milestone_and_assignee(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    milestone_id = workspace_with_project["milestone_id"]
    await make_task(project_id, owner, title="In milestone", milestone_id=milestone_id)
    await make_task(project_id, owner, title="Unassigned")
    await make_task(project_id, owner, title="Assigned", assignee_ids=[member.id])

    by_milestone = await client.get(
        f"/api/projects/{project_id}/board",
        params={"milestone_id": milestone_id},
        headers=owner.headers,
    )
    titles = [
        card["title"]
        for column in by_milestone.json()["columns"]
        for card in column["tasks"]
    ]
    assert titles == ["In milestone"]

    by_assignee = await client.get(
        f"/api/projects/{project_id}/board",
        params={"assignee_id": member.id},
        headers=owner.headers,
    )
    titles = [
        card["title"]
        for column in by_assignee.json()["columns"]
        for card in column["tasks"]
    ]
    assert titles == ["Assigned"]


async def test_list_view_sorts_and_filters(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    await make_task(project_id, owner, title="Low", priority="low", due_date="2026-03-03T00:00:00Z")
    await make_task(
        project_id, owner, title="Critical", priority="critical", due_date="2026-03-01T00:00:00Z"
    )
    await make_task(project_id, owner, title="Medium", priority="medium")

    by_due = await client.get(
        f"/api/projects/{project_id}/tasks",
        params={"sort": "due_date", "order": "asc"},
        headers=owner.headers,
    )
    assert [item["title"] for item in by_due.json()["items"]] == ["Critical", "Low", "Medium"]

    by_priority = await client.get(
        f"/api/projects/{project_id}/tasks",
        params={"sort": "priority", "order": "desc"},
        headers=owner.headers,
    )
    assert by_priority.json()["items"][0]["title"] == "Critical"

    filtered = await client.get(
        f"/api/projects/{project_id}/tasks",
        params={"priority": "low"},
        headers=owner.headers,
    )
    assert [item["title"] for item in filtered.json()["items"]] == ["Low"]
    assert filtered.json()["total"] == 1

    paged = await client.get(
        f"/api/projects/{project_id}/tasks",
        params={"limit": 2, "offset": 0},
        headers=owner.headers,
    )
    assert paged.json()["total"] == 3
    assert len(paged.json()["items"]) == 2


async def test_timeline_view_returns_the_same_cards_with_a_start_date(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    await make_task(
        project_id,
        owner,
        title="Later",
        start_date="2026-03-02T00:00:00Z",
        due_date="2026-03-09T00:00:00Z",
    )
    await make_task(project_id, owner, title="Sooner", due_date="2026-03-05T00:00:00Z")
    await make_task(project_id, owner, title="No dates")

    response = await client.get(
        f"/api/projects/{project_id}/tasks", params={"view": "timeline"}, headers=owner.headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 50
    assert body["offset"] == 0
    # The timeline defaults to due_date ASC with undated tasks last.
    assert [item["title"] for item in body["items"]] == ["Sooner", "Later", "No dates"]

    cards = {item["title"]: item for item in body["items"]}
    assert cards["Later"]["start_date"] == "2026-03-02T00:00:00Z"
    assert cards["Later"]["due_date"] == "2026-03-09T00:00:00Z"
    assert cards["Sooner"]["due_date"] == "2026-03-05T00:00:00Z"
    assert cards["No dates"]["due_date"] is None
    # Every card carries a start_date so the timeline can place it on a bar: a task
    # without an explicit one falls back to the UTC date of created_at.
    for card in body["items"]:
        assert card["start_date"].endswith("T00:00:00Z")

    listed = await client.get(
        f"/api/projects/{project_id}/tasks", params={"view": "list"}, headers=owner.headers
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"] == body["items"]


async def test_list_view_rejects_unknown_sort_and_view(
    client, workspace_with_project
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    bad_sort = await client.get(
        f"/api/projects/{project_id}/tasks", params={"sort": "title"}, headers=owner.headers
    )
    assert bad_sort.status_code == 400
    assert bad_sort.json()["error"]["fields"][0]["field"] == "sort"

    bad_view = await client.get(
        f"/api/projects/{project_id}/tasks", params={"view": "gantt"}, headers=owner.headers
    )
    assert bad_view.status_code == 400
    assert bad_view.json()["error"]["fields"][0]["field"] == "view"


async def test_notifications_can_be_listed_and_marked_read(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    await make_task(project_id, owner, title="One", assignee_ids=[member.id])
    await make_task(project_id, owner, title="Two", assignee_ids=[member.id])

    feed = await client.get("/api/notifications", headers=member.headers)
    body = feed.json()
    assert body["total"] == 2
    assert body["unread_count"] == 2
    assert body["limit"] == 50
    assert body["offset"] == 0
    assert body["items"][0]["read_at"] is None

    first_id = body["items"][0]["id"]
    marked = await client.post(f"/api/notifications/{first_id}/read", headers=member.headers)
    assert marked.status_code == 200, marked.text
    assert marked.json()["read_at"].endswith("Z")

    unread = await client.get(
        "/api/notifications", params={"unread_only": True}, headers=member.headers
    )
    assert unread.json()["total"] == 1
    assert unread.json()["unread_count"] == 1

    read_all = await client.post("/api/notifications/read-all", headers=member.headers)
    assert read_all.status_code == 200
    assert read_all.json()["updated"] == 1

    after = await client.get("/api/notifications", headers=member.headers)
    assert after.json()["unread_count"] == 0


async def test_notifications_are_private(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    await make_task(project_id, owner, title="Mine", assignee_ids=[member.id])

    feed = await client.get("/api/notifications", headers=member.headers)
    notification_id = feed.json()["items"][0]["id"]

    stolen = await client.post(f"/api/notifications/{notification_id}/read", headers=owner.headers)
    assert stolen.status_code == 404

    owner_feed = await client.get("/api/notifications", headers=owner.headers)
    assert owner_feed.json()["total"] == 0
