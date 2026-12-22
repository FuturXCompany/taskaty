from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _iso(delta: timedelta) -> str:
    moment = (datetime.now(timezone.utc) + delta).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


async def test_workload_reports_capacity_and_remaining(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]

    task = await make_task(
        project_id, owner, title="Big piece of work", estimate_hours=50, assignee_ids=[owner.id]
    )
    await client.post(
        f"/api/tasks/{task['id']}/time-entries", json={"hours": 10}, headers=owner.headers
    )

    response = await client.get(f"/api/projects/{project_id}/analytics/workload", headers=owner.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == project_id
    assert body["generated_at"].endswith("Z")

    members = {item["user_id"]: item for item in body["members"]}
    mine = members[owner.id]
    assert mine["active_task_count"] == 1
    assert mine["assigned_estimated_hours"] == 50.0
    assert mine["logged_hours"] == 10.0
    assert mine["remaining_estimated_hours"] == 40.0
    assert mine["weekly_capacity_hours"] == 40.0
    assert mine["capacity_ratio"] == 1.25
    assert mine["over_capacity"] is True
    assert mine["workspace_role"] == "owner"

    idle = members[member.id]
    assert idle["active_task_count"] == 0
    assert idle["capacity_ratio"] == 0.0
    assert idle["over_capacity"] is False
    assert idle["upcoming_deadlines"] == []

    assert body["members"][0]["user_id"] == owner.id


async def test_workload_ignores_completed_tasks(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(
        project_id, owner, title="Done", estimate_hours=20, assignee_ids=[owner.id]
    )
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=owner.headers
    )
    response = await client.get(f"/api/projects/{project_id}/analytics/workload", headers=owner.headers)
    mine = {item["user_id"]: item for item in response.json()["members"]}[owner.id]
    assert mine["active_task_count"] == 0
    assert mine["assigned_estimated_hours"] == 0.0
    assert mine["capacity_ratio"] == 0.0


async def test_workload_lists_upcoming_deadlines(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    for index in range(6):
        await make_task(
            project_id,
            owner,
            title=f"Deadline {index}",
            due_date=_iso(timedelta(days=index + 1)),
            assignee_ids=[owner.id],
        )
    await make_task(
        project_id,
        owner,
        title="Far away",
        due_date=_iso(timedelta(days=30)),
        assignee_ids=[owner.id],
    )

    response = await client.get(f"/api/projects/{project_id}/analytics/workload", headers=owner.headers)
    mine = {item["user_id"]: item for item in response.json()["members"]}[owner.id]
    upcoming = mine["upcoming_deadlines"]
    assert len(upcoming) == 5
    assert [item["title"] for item in upcoming] == [f"Deadline {index}" for index in range(5)]
    assert upcoming[0]["days_until_due"] == 1


async def test_velocity_counts_completed_and_pending(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    done = await make_task(project_id, owner, title="Done", assignee_ids=[owner.id])
    await client.patch(
        f"/api/tasks/{done['id']}/status", json={"status": "completed"}, headers=owner.headers
    )
    await make_task(project_id, owner, title="Still open", assignee_ids=[owner.id])

    response = await client.get(f"/api/projects/{project_id}/analytics/velocity", headers=owner.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == "week"
    assert len(body["buckets"]) == 12
    assert body["from"] == body["buckets"][0]["bucket_start"]
    assert body["to"] < body["buckets"][-1]["bucket_end"]
    assert body["project"]["completed_total"] == 1
    assert body["project"]["pending_total"] == 1
    assert body["buckets"][-1]["completed_count"] == 1
    assert body["buckets"][-1]["pending_count"] == 1

    mine = {item["user_id"]: item for item in body["members"]}[owner.id]
    assert mine["completed_total"] == 1
    assert mine["pending_total"] == 1
    assert len(mine["buckets"]) == 12


async def test_velocity_accepts_a_period_and_bucket_count(
    client, workspace_with_project
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]

    daily = await client.get(
        f"/api/projects/{project_id}/analytics/velocity",
        params={"period": "day", "buckets": 3},
        headers=owner.headers,
    )
    assert daily.status_code == 200, daily.text
    assert len(daily.json()["buckets"]) == 3

    monthly = await client.get(
        f"/api/projects/{project_id}/analytics/velocity",
        params={"period": "month"},
        headers=owner.headers,
    )
    assert len(monthly.json()["buckets"]) == 12

    bad_period = await client.get(
        f"/api/projects/{project_id}/analytics/velocity",
        params={"period": "quarter"},
        headers=owner.headers,
    )
    assert bad_period.status_code == 400
    assert bad_period.json()["error"]["fields"][0]["field"] == "period"

    for value in (0, 53):
        bad_buckets = await client.get(
            f"/api/projects/{project_id}/analytics/velocity",
            params={"buckets": value},
            headers=owner.headers,
        )
        assert bad_buckets.status_code == 400, value
        assert bad_buckets.json()["error"]["fields"][0]["field"] == "buckets"


async def test_milestone_progress_uses_weighted_estimates(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    milestone_id = workspace_with_project["milestone_id"]

    done = await make_task(
        project_id, owner, title="Done", estimate_hours=4, milestone_id=milestone_id
    )
    await client.patch(
        f"/api/tasks/{done['id']}/status", json={"status": "completed"}, headers=owner.headers
    )
    wip = await make_task(
        project_id, owner, title="In flight", estimate_hours=4, milestone_id=milestone_id
    )
    await client.post(
        f"/api/tasks/{wip['id']}/time-entries", json={"hours": 2}, headers=owner.headers
    )

    response = await client.get(
        f"/api/projects/{project_id}/analytics/milestones", headers=owner.headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == project_id
    entry = {item["milestone_id"]: item for item in body["milestones"]}[milestone_id]
    assert entry["task_count"] == 2
    assert entry["completed_task_count"] == 1
    assert entry["total_weight"] == 8.0
    assert entry["weighted_progress"] == 5.0
    assert entry["completion_percent"] == 62.5
    assert entry["estimated_hours"] == 8.0
    assert entry["logged_hours"] == 2.0


async def test_unestimated_tasks_carry_a_weight_of_one(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    milestone_id = workspace_with_project["milestone_id"]
    task = await make_task(project_id, owner, title="No estimate", milestone_id=milestone_id)
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=owner.headers
    )
    response = await client.get(
        f"/api/projects/{project_id}/analytics/milestones", headers=owner.headers
    )
    entry = {item["milestone_id"]: item for item in response.json()["milestones"]}[milestone_id]
    assert entry["total_weight"] == 1.0
    assert entry["completion_percent"] == 100.0


async def test_milestone_is_overdue_when_the_target_date_has_passed(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]

    late = await client.post(
        f"/api/projects/{project_id}/milestones",
        json={"title": "Already late", "target_date": _iso(timedelta(days=-3))},
        headers=owner.headers,
    )
    late_id = late.json()["id"]
    await make_task(project_id, owner, title="Open", milestone_id=late_id)

    ahead = await client.post(
        f"/api/projects/{project_id}/milestones",
        json={"title": "Still ahead", "target_date": _iso(timedelta(days=30))},
        headers=owner.headers,
    )
    ahead_id = ahead.json()["id"]
    await make_task(project_id, owner, title="Planned", milestone_id=ahead_id)

    response = await client.get(
        f"/api/projects/{project_id}/analytics/milestones", headers=owner.headers
    )
    entries = {item["milestone_id"]: item for item in response.json()["milestones"]}
    assert entries[late_id]["is_overdue"] is True
    assert entries[ahead_id]["is_overdue"] is False
