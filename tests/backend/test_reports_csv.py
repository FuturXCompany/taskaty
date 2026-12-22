"""Issue #8 - the status report and its CSV export."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone


async def _task(client, fixture, **overrides):
    payload = {"title": "Task"}
    payload.update(overrides)
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _seed_report(client, fixture):
    now = datetime.now(timezone.utc)
    completed = await _task(
        client,
        fixture,
        title="Define the data model",
        estimate_hours=5.0,
        milestone_id=fixture.milestone["id"],
        assignee_ids=[fixture.ada["id"]],
    )
    await client.post(
        f"/api/tasks/{completed['id']}/time-entries", json={"hours": 5.5}, headers=fixture.ada["headers"]
    )
    await client.patch(
        f"/api/tasks/{completed['id']}/status", json={"status": "completed"}, headers=fixture.owner["headers"]
    )

    delayed = await _task(
        client,
        fixture,
        title="Design the board API",
        estimate_hours=6.0,
        priority="high",
        due_date=(now - timedelta(days=2)).isoformat(),
        milestone_id=fixture.milestone["id"],
        assignee_ids=[fixture.ada["id"]],
    )
    await client.patch(
        f"/api/tasks/{delayed['id']}/status", json={"status": "in_progress"}, headers=fixture.owner["headers"]
    )
    await client.post(
        f"/api/tasks/{delayed['id']}/comments",
        json={"body": "Blocked on the staging credentials", "is_blocker": True},
        headers=fixture.ada["headers"],
    )
    return completed, delayed


async def test_status_report_json(client, workspace_with_project):
    fixture = await workspace_with_project()
    completed, delayed = await _seed_report(client, fixture)

    response = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status", headers=fixture.owner["headers"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_name"] == "Q1 Platform"
    assert body["summary"]["completed_count"] == 1
    assert body["summary"]["delayed_count"] == 1
    assert body["summary"]["blocker_count"] == 1
    assert body["summary"]["total_estimated_hours"] == 11.0
    assert body["summary"]["total_logged_hours"] == 5.5

    assert body["completed"][0]["task_id"] == completed["id"]
    assert body["completed"][0]["milestone"] == "Beta"
    assert body["completed"][0]["assignees"] == ["Ada Lovelace"]
    assert body["completed"][0]["logged_hours"] == 5.5

    assert body["delayed"][0]["task_id"] == delayed["id"]
    assert body["delayed"][0]["days_overdue"] == 2
    assert body["delayed"][0]["status"] == "in_progress"
    assert body["delayed"][0]["priority"] == "high"

    assert body["blockers"][0]["task_id"] == delayed["id"]
    assert body["blockers"][0]["author"] == "Ada Lovelace"
    assert body["blockers"][0]["body"] == "Blocked on the staging credentials"
    assert body["window"]["since"].endswith("Z")
    assert body["window"]["until"].endswith("Z")


async def test_status_report_csv(client, workspace_with_project):
    fixture = await workspace_with_project()
    completed, delayed = await _seed_report(client, fixture)

    response = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status?format=csv",
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    today = datetime.now(timezone.utc).date().isoformat()
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="taskaty-status-q1-platform-{today}.csv"'
    )
    assert response.text.startswith("\ufeff")

    rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
    assert rows[0] == [
        "section",
        "task_id",
        "title",
        "status",
        "priority",
        "assignees",
        "due_date",
        "completed_at",
        "estimate_hours",
        "logged_hours",
        "milestone",
        "detail",
    ]
    assert len(rows) == 4

    completed_row = dict(zip(rows[0], rows[1]))
    assert completed_row["section"] == "completed"
    assert completed_row["task_id"] == completed["id"]
    assert completed_row["status"] == "completed"
    assert completed_row["assignees"] == "Ada Lovelace"
    assert completed_row["estimate_hours"] == "5.00"
    assert completed_row["logged_hours"] == "5.50"
    assert completed_row["milestone"] == "Beta"
    assert completed_row["detail"] == ""
    assert completed_row["completed_at"].endswith("Z")

    delayed_row = dict(zip(rows[0], rows[2]))
    assert delayed_row["section"] == "delayed"
    assert delayed_row["task_id"] == delayed["id"]
    assert delayed_row["completed_at"] == ""
    assert delayed_row["detail"] == "2"
    assert delayed_row["logged_hours"] == "0.00"

    blocker_row = dict(zip(rows[0], rows[3]))
    assert blocker_row["section"] == "blocker"
    assert blocker_row["task_id"] == delayed["id"]
    assert blocker_row["title"] == "Design the board API"
    assert blocker_row["detail"] == "Blocked on the staging credentials"
    assert blocker_row["completed_at"] == ""


async def test_csv_quotes_commas_and_newlines(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture, title="Task, with a comma")
    await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": 'Blocked: "quoted", and a newline\nsecond line', "is_blocker": True},
        headers=fixture.ada["headers"],
    )
    response = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status?format=csv",
        headers=fixture.owner["headers"],
    )
    rows = list(csv.reader(io.StringIO(response.text.lstrip("\ufeff"))))
    blocker_row = dict(zip(rows[0], rows[1]))
    assert blocker_row["title"] == "Task, with a comma"
    assert blocker_row["detail"] == 'Blocked: "quoted", and a newline\nsecond line'


async def test_csv_filename_slugifies_the_project_name(client, workspace_with_project):
    fixture = await workspace_with_project()
    renamed = await client.patch(
        f"/api/projects/{fixture.project['id']}",
        json={"name": "R&D / 2026"},
        headers=fixture.owner["headers"],
    )
    assert renamed.status_code == 200
    response = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status?format=csv",
        headers=fixture.owner["headers"],
    )
    today = datetime.now(timezone.utc).date().isoformat()
    assert f"taskaty-status-r-d-2026-{today}.csv" in response.headers["content-disposition"]


async def test_report_window_parameters_are_validated(client, workspace_with_project):
    fixture = await workspace_with_project()
    response = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status?since=not-a-date",
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "since"

    bad_format = await client.get(
        f"/api/projects/{fixture.project['id']}/reports/status?format=xml",
        headers=fixture.owner["headers"],
    )
    assert bad_format.status_code == 400
