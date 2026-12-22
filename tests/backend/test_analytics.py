"""Issue #8 - workload, velocity and milestone analytics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


async def _task(client, fixture, **overrides):
    payload = {"title": "Task"}
    payload.update(overrides)
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_workload_numbers_and_capacity_ratio(client, workspace_with_project):
    fixture = await workspace_with_project()
    soon = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    await _task(
        client,
        fixture,
        title="Design the board API",
        estimate_hours=4.0,
        due_date=soon,
        assignee_ids=[fixture.ada["id"]],
    )
    second = await _task(
        client,
        fixture,
        title="Write the OpenAPI schema",
        estimate_hours=6.0,
        assignee_ids=[fixture.ada["id"]],
    )
    await client.post(
        f"/api/tasks/{second['id']}/time-entries", json={"hours": 2.0}, headers=fixture.ada["headers"]
    )

    response = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/workload", headers=fixture.owner["headers"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == fixture.project["id"]
    members = {member["display_name"]: member for member in body["members"]}
    assert set(members) == {"Olive Owner", "Ada Lovelace", "Grace Hopper"}

    ada = members["Ada Lovelace"]
    assert ada["active_task_count"] == 2
    assert ada["assigned_estimated_hours"] == 10.0
    assert ada["logged_hours"] == 2.0
    assert ada["remaining_estimated_hours"] == 8.0
    assert ada["weekly_capacity_hours"] == 40.0
    assert ada["capacity_ratio"] == 0.25
    assert ada["over_capacity"] is False
    assert ada["workspace_role"] == "member"
    assert len(ada["upcoming_deadlines"]) == 1
    assert ada["upcoming_deadlines"][0]["title"] == "Design the board API"
    assert ada["upcoming_deadlines"][0]["days_until_due"] == 2

    grace = members["Grace Hopper"]
    assert grace["active_task_count"] == 0
    assert grace["capacity_ratio"] == 0.0
    assert grace["over_capacity"] is False

    assert body["members"][0]["display_name"] == "Ada Lovelace"


async def test_over_capacity_is_evaluated_on_the_rounded_ratio(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    await make_user("busy@example.com", display_name="Busy Bee", weekly_capacity_hours=10)
    await client.post(
        f"/api/workspaces/{fixture.workspace['id']}/members",
        json={"email": "busy@example.com", "role": "member"},
        headers=fixture.owner["headers"],
    )
    busy = (await client.get("/api/workspaces", headers=fixture.owner["headers"])).json()
    assert busy["total"] == 1
    member = next(
        item
        for item in (
            await client.get(f"/api/workspaces/{fixture.workspace['id']}/members", headers=fixture.owner["headers"])
        ).json()["items"]
        if item["email"] == "busy@example.com"
    )
    await _task(client, fixture, title="Heavy", estimate_hours=12.0, assignee_ids=[member["user_id"]])

    body = (
        await client.get(
            f"/api/projects/{fixture.project['id']}/analytics/workload", headers=fixture.owner["headers"]
        )
    ).json()
    entry = next(item for item in body["members"] if item["display_name"] == "Busy Bee")
    assert entry["capacity_ratio"] == 1.2
    assert entry["over_capacity"] is True


async def test_velocity_buckets_and_totals(client, workspace_with_project):
    fixture = await workspace_with_project()
    completed = await _task(client, fixture, title="Completed", assignee_ids=[fixture.ada["id"]])
    await _task(client, fixture, title="Pending", assignee_ids=[fixture.ada["id"]])
    await client.patch(
        f"/api/tasks/{completed['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )

    response = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/velocity?period=day&buckets=2",
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == "day"
    assert len(body["buckets"]) == 2
    today = datetime.now(timezone.utc).date()
    assert body["buckets"][-1]["label"] == today.isoformat()
    assert body["buckets"][-1]["completed_count"] == 1
    assert body["buckets"][-1]["pending_count"] == 1
    assert body["buckets"][0]["completed_count"] == 0
    assert body["to"] == today.isoformat()
    assert body["from"] == (today - timedelta(days=1)).isoformat()
    assert body["project"]["completed_total"] == 1
    assert body["project"]["pending_total"] == 1
    assert body["project"]["average_completed_per_bucket"] == 0.5

    ada = next(member for member in body["members"] if member["display_name"] == "Ada Lovelace")
    assert ada["completed_total"] == 1
    assert ada["pending_total"] == 1
    assert ada["average_completed_per_bucket"] == 0.5
    grace = next(member for member in body["members"] if member["display_name"] == "Grace Hopper")
    assert grace["completed_total"] == 0


async def test_velocity_week_and_month_labels(client, workspace_with_project):
    fixture = await workspace_with_project()
    week = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/velocity?period=week",
        headers=fixture.owner["headers"],
    )
    assert week.status_code == 200
    assert len(week.json()["buckets"]) == 12
    assert "-W" in week.json()["buckets"][-1]["label"]

    month = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/velocity?period=month",
        headers=fixture.owner["headers"],
    )
    assert month.status_code == 200
    assert len(month.json()["buckets"]) == 12
    assert len(month.json()["buckets"][-1]["label"]) == 7


async def test_velocity_rejects_bad_period_and_bucket_count(client, workspace_with_project):
    fixture = await workspace_with_project()
    bad_period = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/velocity?period=quarter",
        headers=fixture.owner["headers"],
    )
    assert bad_period.status_code == 400
    bad_buckets = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/velocity?buckets=99",
        headers=fixture.owner["headers"],
    )
    assert bad_buckets.status_code == 400


async def test_milestone_completion_percentage(client, workspace_with_project):
    fixture = await workspace_with_project()
    done = await _task(
        client, fixture, title="Done", estimate_hours=4.0, milestone_id=fixture.milestone["id"]
    )
    await client.patch(
        f"/api/tasks/{done['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )
    in_flight = await _task(
        client, fixture, title="In flight", estimate_hours=6.0, milestone_id=fixture.milestone["id"]
    )
    await client.post(
        f"/api/tasks/{in_flight['id']}/time-entries", json={"hours": 3.0}, headers=fixture.ada["headers"]
    )

    response = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/milestones", headers=fixture.owner["headers"]
    )
    assert response.status_code == 200, response.text
    milestone = response.json()["milestones"][0]
    assert milestone["milestone_id"] == fixture.milestone["id"]
    assert milestone["task_count"] == 2
    assert milestone["completed_task_count"] == 1
    assert milestone["total_weight"] == 10.0
    assert milestone["weighted_progress"] == 5.5
    assert milestone["completion_percent"] == 55.0
    assert milestone["estimated_hours"] == 10.0
    assert milestone["logged_hours"] == 3.0
    assert milestone["is_overdue"] is False


async def test_milestone_without_tasks_is_zero_percent(client, workspace_with_project):
    fixture = await workspace_with_project()
    response = await client.get(
        f"/api/projects/{fixture.project['id']}/analytics/milestones", headers=fixture.owner["headers"]
    )
    milestone = response.json()["milestones"][0]
    assert milestone["completion_percent"] == 0.0
    assert milestone["task_count"] == 0


async def test_analytics_requires_manager_role(client, workspace_with_project):
    fixture = await workspace_with_project()
    for path in (
        f"/api/projects/{fixture.project['id']}/analytics/workload",
        f"/api/projects/{fixture.project['id']}/analytics/velocity",
        f"/api/projects/{fixture.project['id']}/analytics/milestones",
        f"/api/projects/{fixture.project['id']}/reports/status",
    ):
        response = await client.get(path, headers=fixture.ada["headers"])
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "forbidden"


async def test_analytics_never_leaks_other_workspaces(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    other_owner = await make_user("other@example.com")
    other_workspace = (
        await client.post("/api/workspaces", json={"name": "Other"}, headers=other_owner["headers"])
    ).json()
    other_project = (
        await client.post(
            f"/api/workspaces/{other_workspace['id']}/projects",
            json={"name": "Other project"},
            headers=other_owner["headers"],
        )
    ).json()
    await client.post(
        f"/api/projects/{other_project['id']}/tasks",
        json={"title": "Secret task", "estimate_hours": 100.0},
        headers=other_owner["headers"],
    )

    workload = (
        await client.get(
            f"/api/projects/{fixture.project['id']}/analytics/workload", headers=fixture.owner["headers"]
        )
    ).json()
    assert all(member["assigned_estimated_hours"] == 0.0 for member in workload["members"])

    velocity = (
        await client.get(
            f"/api/projects/{fixture.project['id']}/analytics/velocity", headers=fixture.owner["headers"]
        )
    ).json()
    assert velocity["project"]["pending_total"] == 0

    denied = await client.get(
        f"/api/projects/{other_project['id']}/analytics/workload", headers=fixture.owner["headers"]
    )
    assert denied.status_code == 403
