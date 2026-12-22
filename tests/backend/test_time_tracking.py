from __future__ import annotations


async def test_create_a_manual_time_entry(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(
        f"/api/tasks/{task['id']}/time-entries",
        json={"hours": 1.5, "entry_date": "2026-03-02", "note": "Pairing"},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["hours"] == 1.5
    assert body["entry_date"] == "2026-03-02"
    assert body["note"] == "Pairing"
    assert body["source"] == "manual"
    assert body["user"]["id"] == owner.id

    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert detail.json()["logged_hours"] == 1.5


async def test_time_entry_hours_are_validated(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    for value in (0, -1, 24.5):
        response = await client.post(
            f"/api/tasks/{task['id']}/time-entries",
            json={"hours": value},
            headers=owner.headers,
        )
        assert response.status_code == 400, value
        assert response.json()["error"]["fields"][0]["field"] == "hours"


async def test_time_entry_list_reports_total_hours_over_the_whole_set(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    for hours in (1, 2, 3):
        await client.post(
            f"/api/tasks/{task['id']}/time-entries", json={"hours": hours}, headers=owner.headers
        )
    response = await client.get(
        f"/api/tasks/{task['id']}/time-entries",
        params={"limit": 2, "offset": 0},
        headers=owner.headers,
    )
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["total_hours"] == 6.0


async def test_timer_start_and_stop_creates_a_time_entry(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    started = await client.post(f"/api/tasks/{task['id']}/timer/start", headers=owner.headers)
    assert started.status_code == 201, started.text
    timer = started.json()
    assert timer["stopped_previous"] is False
    assert timer["stopped_at"] is None
    assert timer["task_id"] == task["id"]

    active = await client.get("/api/timers/active", headers=owner.headers)
    assert active.json()["timer"]["id"] == timer["id"]

    stopped = await client.post(f"/api/tasks/{task['id']}/timer/stop", headers=owner.headers)
    assert stopped.status_code == 200, stopped.text
    body = stopped.json()
    assert body["timer"]["stopped_at"].endswith("Z")
    assert body["time_entry"]["source"] == "timer"
    assert body["time_entry"]["hours"] >= 0.01

    idle = await client.get("/api/timers/active", headers=owner.headers)
    assert idle.json()["timer"] is None


async def test_starting_a_timer_stops_the_previous_one(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    first = await make_task(project_id, owner, title="First")
    second = await make_task(project_id, owner, title="Second")

    await client.post(f"/api/tasks/{first['id']}/timer/start", headers=owner.headers)
    restarted = await client.post(f"/api/tasks/{second['id']}/timer/start", headers=owner.headers)
    assert restarted.status_code == 201, restarted.text
    assert restarted.json()["stopped_previous"] is True

    entries = await client.get(f"/api/tasks/{first['id']}/time-entries", headers=owner.headers)
    assert entries.json()["total"] == 1
    assert entries.json()["items"][0]["source"] == "timer"

    active = await client.get("/api/timers/active", headers=owner.headers)
    assert active.json()["timer"]["task_id"] == second["id"]


async def test_stopping_without_a_running_timer_returns_409(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(f"/api/tasks/{task['id']}/timer/stop", headers=owner.headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_timers_are_per_user(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    await client.post(f"/api/tasks/{task['id']}/timer/start", headers=owner.headers)
    member_active = await client.get("/api/timers/active", headers=member.headers)
    assert member_active.json()["timer"] is None

    member_stop = await client.post(f"/api/tasks/{task['id']}/timer/stop", headers=member.headers)
    assert member_stop.status_code == 409


async def test_deleting_a_time_entry_respects_ownership(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    created = await client.post(
        f"/api/tasks/{task['id']}/time-entries", json={"hours": 2}, headers=member.headers
    )
    entry_id = created.json()["id"]

    other = await client.post(
        f"/api/tasks/{task['id']}/time-entries", json={"hours": 1}, headers=owner.headers
    )
    forbidden = await client.delete(
        f"/api/time-entries/{other.json()['id']}", headers=member.headers
    )
    assert forbidden.status_code == 403

    allowed = await client.delete(f"/api/time-entries/{entry_id}", headers=member.headers)
    assert allowed.status_code == 204

    remaining = await client.get(f"/api/tasks/{task['id']}/time-entries", headers=owner.headers)
    assert remaining.json()["total"] == 1

    missing = await client.delete(
        "/api/time-entries/00000000-0000-4000-8000-000000000000", headers=owner.headers
    )
    assert missing.status_code == 404
