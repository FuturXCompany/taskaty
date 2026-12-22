"""Issue #5 - time tracking, the start/stop timer and deadline alerts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


async def _task(client, fixture, **overrides):
    payload = {"title": "Design the board API"}
    payload.update(overrides)
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_log_hours_and_read_the_total(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    first = await client.post(
        f"/api/tasks/{task['id']}/time-entries",
        json={"hours": 1.5, "entry_date": "2026-01-06", "note": "Paired on the board API"},
        headers=fixture.ada["headers"],
    )
    assert first.status_code == 201, first.text
    entry = first.json()
    assert entry["hours"] == 1.5
    assert entry["entry_date"] == "2026-01-06"
    assert entry["source"] == "manual"
    assert entry["user"]["display_name"] == "Ada Lovelace"

    await client.post(
        f"/api/tasks/{task['id']}/time-entries", json={"hours": 2.25}, headers=fixture.grace["headers"]
    )
    listing = await client.get(f"/api/tasks/{task['id']}/time-entries", headers=fixture.ada["headers"])
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert body["total_hours"] == 3.75

    detail = await client.get(f"/api/tasks/{task['id']}", headers=fixture.ada["headers"])
    assert detail.json()["logged_hours"] == 3.75


async def test_invalid_hours_are_rejected(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    for hours in (0, -1, 25):
        response = await client.post(
            f"/api/tasks/{task['id']}/time-entries", json={"hours": hours}, headers=fixture.ada["headers"]
        )
        assert response.status_code == 400, hours
        assert response.json()["error"]["fields"][0]["field"] == "hours"


async def test_timer_start_and_stop_creates_a_time_entry(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    started = await client.post(f"/api/tasks/{task['id']}/timer/start", headers=fixture.ada["headers"])
    assert started.status_code == 201, started.text
    timer = started.json()
    assert timer["stopped_at"] is None
    assert timer["stopped_previous"] is False
    assert timer["user_id"] == fixture.ada["id"]

    active = await client.get("/api/timers/active", headers=fixture.ada["headers"])
    assert active.json()["timer"]["id"] == timer["id"]

    stopped = await client.post(f"/api/tasks/{task['id']}/timer/stop", headers=fixture.ada["headers"])
    assert stopped.status_code == 200, stopped.text
    body = stopped.json()
    assert body["timer"]["stopped_at"] is not None
    assert body["timer"]["stopped_previous"] is False
    assert body["time_entry"]["source"] == "timer"
    assert body["time_entry"]["hours"] >= 0.01

    after = await client.get("/api/timers/active", headers=fixture.ada["headers"])
    assert after.json()["timer"] is None


async def test_starting_a_second_timer_stops_the_previous_one(client, workspace_with_project):
    fixture = await workspace_with_project()
    first_task = await _task(client, fixture, title="First")
    second_task = await _task(client, fixture, title="Second")
    await client.post(f"/api/tasks/{first_task['id']}/timer/start", headers=fixture.ada["headers"])

    second = await client.post(f"/api/tasks/{second_task['id']}/timer/start", headers=fixture.ada["headers"])
    assert second.status_code == 201
    assert second.json()["stopped_previous"] is True

    entries = await client.get(f"/api/tasks/{first_task['id']}/time-entries", headers=fixture.ada["headers"])
    assert entries.json()["total"] == 1
    assert entries.json()["items"][0]["source"] == "timer"

    active = await client.get("/api/timers/active", headers=fixture.ada["headers"])
    assert active.json()["timer"]["task_id"] == second_task["id"]


async def test_stopping_without_a_running_timer_returns_409(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    response = await client.post(f"/api/tasks/{task['id']}/timer/stop", headers=fixture.ada["headers"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_time_entry_deletion_permissions(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    entry = (
        await client.post(
            f"/api/tasks/{task['id']}/time-entries", json={"hours": 1}, headers=fixture.ada["headers"]
        )
    ).json()

    denied = await client.delete(f"/api/time-entries/{entry['id']}", headers=fixture.grace["headers"])
    assert denied.status_code == 403

    allowed = await client.delete(f"/api/time-entries/{entry['id']}", headers=fixture.ada["headers"])
    assert allowed.status_code == 204

    listing = await client.get(f"/api/tasks/{task['id']}/time-entries", headers=fixture.ada["headers"])
    assert listing.json()["total_hours"] == 0.0


async def test_deadline_alert_job_creates_reminders_and_overdue_notifications(
    client, workspace_with_project, make_user
):
    fixture = await workspace_with_project()
    admin = await make_user("admin@example.com", role="admin")
    now = datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc)

    due_soon = await _task(
        client,
        fixture,
        title="Due soon",
        due_date=(now + timedelta(hours=6)).isoformat(),
        assignee_ids=[fixture.ada["id"], fixture.grace["id"]],
    )
    overdue = await _task(
        client,
        fixture,
        title="Overdue",
        due_date=(now - timedelta(days=2)).isoformat(),
        assignee_ids=[fixture.ada["id"]],
    )

    response = await client.post(
        "/api/jobs/deadline-alerts", json={"now": now.isoformat()}, headers=admin["headers"]
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["reminders_created"] == 2
    assert result["overdue_flagged"] == 1
    assert result["overdue_notifications_created"] == 1
    assert result["skipped_duplicates"] == 0
    assert result["ran_at"] == "2026-01-06T09:00:00Z"

    ada_notifications = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()
    types = [item["type"] for item in ada_notifications["items"]]
    assert types.count("deadline_reminder") == 1
    assert types.count("overdue") == 0

    owner_notifications = (await client.get("/api/notifications", headers=fixture.owner["headers"])).json()
    assert [item["type"] for item in owner_notifications["items"]] == ["overdue"]
    assert owner_notifications["items"][0]["task_id"] == overdue["id"]

    detail = await client.get(f"/api/tasks/{overdue['id']}", headers=fixture.owner["headers"])
    assert detail.json()["is_overdue"] is True
    assert due_soon["id"]


async def test_deadline_alert_job_is_idempotent(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    admin = await make_user("admin@example.com", role="admin")
    now = datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc)
    await _task(
        client,
        fixture,
        title="Due soon",
        due_date=(now + timedelta(hours=6)).isoformat(),
        assignee_ids=[fixture.ada["id"]],
    )
    await _task(
        client,
        fixture,
        title="Overdue",
        due_date=(now - timedelta(days=1)).isoformat(),
        assignee_ids=[fixture.ada["id"]],
    )

    first = await client.post(
        "/api/jobs/deadline-alerts", json={"now": now.isoformat()}, headers=admin["headers"]
    )
    second = await client.post(
        "/api/jobs/deadline-alerts", json={"now": now.isoformat()}, headers=admin["headers"]
    )
    assert first.json()["reminders_created"] == 1
    assert first.json()["overdue_notifications_created"] == 1
    assert second.json()["reminders_created"] == 0
    assert second.json()["overdue_notifications_created"] == 0
    assert second.json()["overdue_flagged"] == 0
    assert second.json()["skipped_duplicates"] == 2

    ada_notifications = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()
    assert ada_notifications["total"] == 1


async def test_deadline_alert_job_requires_admin(client, workspace_with_project):
    fixture = await workspace_with_project()
    for headers in (fixture.owner["headers"], fixture.ada["headers"]):
        response = await client.post("/api/jobs/deadline-alerts", headers=headers)
        assert response.status_code == 403


async def test_completed_tasks_are_not_flagged_overdue(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    admin = await make_user("admin@example.com", role="admin")
    now = datetime(2026, 1, 6, 9, 0, tzinfo=timezone.utc)
    task = await _task(
        client,
        fixture,
        title="Done already",
        due_date=(now - timedelta(days=3)).isoformat(),
        assignee_ids=[fixture.ada["id"]],
    )
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )
    result = await client.post(
        "/api/jobs/deadline-alerts", json={"now": now.isoformat()}, headers=admin["headers"]
    )
    assert result.json()["overdue_flagged"] == 0
    assert result.json()["reminders_created"] == 0
