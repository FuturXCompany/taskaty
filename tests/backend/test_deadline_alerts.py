from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _iso(delta: timedelta) -> str:
    moment = (datetime.now(timezone.utc) + delta).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


async def test_reminder_is_created_for_a_task_due_within_the_window(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    await make_task(
        project_id,
        owner,
        title="Due soon",
        due_date=_iso(timedelta(hours=6)),
        assignee_ids=[member.id],
    )

    response = await client.post("/api/jobs/deadline-alerts", json={}, headers=admin.headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["reminders_created"] == 1
    assert result["overdue_flagged"] == 0
    assert result["overdue_notifications_created"] == 0
    assert result["skipped_duplicates"] == 0
    assert result["ran_at"].endswith("Z")

    feed = await client.get("/api/notifications", headers=member.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert "deadline_reminder" in types


async def test_no_reminder_outside_the_window(client, workspace_with_project, make_task, make_user):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    await make_task(
        project_id,
        owner,
        title="Due later",
        due_date=_iso(timedelta(days=5)),
        assignee_ids=[member.id],
    )

    response = await client.post("/api/jobs/deadline-alerts", json={}, headers=admin.headers)
    assert response.json()["reminders_created"] == 0


async def test_overdue_tasks_are_flagged_and_managers_notified(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    task = await make_task(project_id, owner, title="Late", due_date=_iso(timedelta(hours=1)))
    assert task["is_overdue"] is False

    later = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0)
    response = await client.post(
        "/api/jobs/deadline-alerts",
        json={"now": later.isoformat().replace("+00:00", "Z")},
        headers=admin.headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["overdue_flagged"] == 1
    assert result["overdue_notifications_created"] == 1

    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert detail.json()["is_overdue"] is True

    feed = await client.get("/api/notifications", headers=owner.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert "overdue" in types


async def test_overdue_notification_reaches_a_global_project_manager(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")
    planner = await make_user("planner@example.com", "Pat Planner", role="project_manager")
    await client.post(
        f"/api/workspaces/{workspace_id}/members",
        json={"email": planner.email, "role": "member"},
        headers=owner.headers,
    )

    await make_task(project_id, owner, title="Late", due_date=_iso(timedelta(hours=1)))
    later = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0)
    response = await client.post(
        "/api/jobs/deadline-alerts",
        json={"now": later.isoformat().replace("+00:00", "Z")},
        headers=admin.headers,
    )
    assert response.status_code == 200, response.text
    # The owner and the global project_manager are both managers of the workspace.
    assert response.json()["overdue_notifications_created"] == 2

    feed = await client.get("/api/notifications", headers=planner.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert "overdue" in types


async def test_a_second_run_does_not_duplicate_notifications(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    await make_task(
        project_id,
        owner,
        title="Due soon",
        due_date=_iso(timedelta(hours=6)),
        assignee_ids=[member.id],
    )

    first = await client.post("/api/jobs/deadline-alerts", json={}, headers=admin.headers)
    assert first.json()["reminders_created"] == 1

    second = await client.post("/api/jobs/deadline-alerts", json={}, headers=admin.headers)
    assert second.json()["reminders_created"] == 0
    assert second.json()["skipped_duplicates"] == 1

    feed = await client.get("/api/notifications", headers=member.headers)
    assert [item["type"] for item in feed.json()["items"]].count("deadline_reminder") == 1


async def test_completed_tasks_are_skipped(client, workspace_with_project, make_task, make_user):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    admin = await make_user("admin@example.com", "Ada Admin", role="admin")

    task = await make_task(
        project_id,
        owner,
        title="Already done",
        due_date=_iso(timedelta(hours=6)),
        assignee_ids=[member.id],
    )
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "completed"}, headers=owner.headers
    )

    response = await client.post("/api/jobs/deadline-alerts", json={}, headers=admin.headers)
    assert response.json()["reminders_created"] == 0
    assert response.json()["overdue_flagged"] == 0


async def test_only_an_admin_can_trigger_the_job(client, workspace_with_project, make_user):
    owner = workspace_with_project["owner"]
    planner = await make_user("planner@example.com", "Pat Planner", role="project_manager")
    for actor in (owner, planner):
        response = await client.post("/api/jobs/deadline-alerts", json={}, headers=actor.headers)
        assert response.status_code == 403

    anonymous = await client.post("/api/jobs/deadline-alerts", json={})
    assert anonymous.status_code == 401


async def test_the_sweep_can_be_run_from_the_command_line(app, workspace_with_project, make_task):
    from app.jobs.deadline_alerts import run_deadline_alerts

    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    await make_task(
        project_id,
        owner,
        title="Due soon",
        due_date=_iso(timedelta(hours=3)),
        assignee_ids=[member.id],
    )

    session = app.state.session_factory()
    try:
        result = run_deadline_alerts(session, settings=app.state.settings)
    finally:
        session.close()
    assert result.reminders_created == 1
    assert result.as_dict()["ran_at"].endswith("Z")
