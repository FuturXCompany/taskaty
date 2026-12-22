from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

CSV_HEADER = [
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


def _iso(delta: timedelta) -> str:
    moment = (datetime.now(timezone.utc) + delta).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


async def _seed_report(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    milestone_id = workspace_with_project["milestone_id"]

    shipped = await make_task(
        project_id,
        owner,
        title="Shipped feature",
        estimate_hours=4,
        milestone_id=milestone_id,
        assignee_ids=[member.id],
    )
    await client.post(
        f"/api/tasks/{shipped['id']}/time-entries", json={"hours": 3}, headers=member.headers
    )
    await client.patch(
        f"/api/tasks/{shipped['id']}/status", json={"status": "completed"}, headers=owner.headers
    )

    late = await make_task(
        project_id, owner, title="Late task", due_date=_iso(timedelta(days=-2)), priority="high"
    )
    await client.post(
        f"/api/tasks/{late['id']}/comments",
        json={"body": "Blocked on the review", "is_blocker": True},
        headers=owner.headers,
    )
    return owner, member, project_id, shipped, late


async def test_status_report_json(client, workspace_with_project, make_task):
    owner, member, project_id, shipped, late = await _seed_report(
        client, workspace_with_project, make_task
    )
    response = await client.get(f"/api/projects/{project_id}/reports/status", headers=owner.headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == project_id
    assert body["project_name"] == "Q1 Platform"
    assert body["generated_at"].endswith("Z")
    assert body["window"]["since"] < body["window"]["until"]

    summary = body["summary"]
    assert summary["completed_count"] == 1
    assert summary["delayed_count"] == 1
    assert summary["blocker_count"] == 1
    assert summary["total_estimated_hours"] == 4.0
    assert summary["total_logged_hours"] == 3.0

    completed = body["completed"][0]
    assert completed["task_id"] == shipped["id"]
    assert completed["title"] == "Shipped feature"
    assert completed["milestone"] == "Beta"
    assert completed["assignees"] == ["Mia Member"]
    assert completed["logged_hours"] == 3.0
    assert completed["completed_at"].endswith("Z")

    delayed = body["delayed"][0]
    assert delayed["task_id"] == late["id"]
    assert delayed["days_overdue"] == 2
    assert delayed["status"] == "todo"
    assert delayed["priority"] == "high"

    blocker = body["blockers"][0]
    assert blocker["task_id"] == late["id"]
    assert blocker["body"] == "Blocked on the review"
    assert blocker["author"] == "Olive Owner"


async def test_status_report_window_filters_completed_tasks(
    client, workspace_with_project, make_task
):
    owner, _member, project_id, _shipped, _late = await _seed_report(
        client, workspace_with_project, make_task
    )
    response = await client.get(
        f"/api/projects/{project_id}/reports/status",
        params={"since": _iso(timedelta(days=30)), "until": _iso(timedelta(days=-1))},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["completed_count"] == 0


async def test_status_report_csv(client, workspace_with_project, make_task):
    owner, _member, project_id, shipped, late = await _seed_report(
        client, workspace_with_project, make_task
    )
    response = await client.get(
        f"/api/projects/{project_id}/reports/status",
        params={"format": "csv"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="taskaty-status-q1-platform-')
    assert disposition.endswith('.csv"')

    raw = response.content
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == CSV_HEADER
    assert [row[0] for row in rows[1:]] == ["completed", "delayed", "blocker"]

    completed_row = dict(zip(CSV_HEADER, rows[1], strict=True))
    assert completed_row["task_id"] == shipped["id"]
    assert completed_row["status"] == "completed"
    assert completed_row["assignees"] == "Mia Member"
    assert completed_row["estimate_hours"] == "4.00"
    assert completed_row["logged_hours"] == "3.00"
    assert completed_row["milestone"] == "Beta"

    delayed_row = dict(zip(CSV_HEADER, rows[2], strict=True))
    assert delayed_row["task_id"] == late["id"]
    assert delayed_row["detail"] == "2"

    blocker_row = dict(zip(CSV_HEADER, rows[3], strict=True))
    assert blocker_row["detail"] == "Blocked on the review"


async def test_csv_quotes_commas_and_quotes(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    await make_task(
        project_id,
        owner,
        title='Fix "quoted", comma',
        due_date=_iso(timedelta(days=-1)),
    )
    response = await client.get(
        f"/api/projects/{project_id}/reports/status",
        params={"format": "csv"},
        headers=owner.headers,
    )
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[1][2] == 'Fix "quoted", comma'


async def test_status_report_rejects_an_unknown_format(
    client, workspace_with_project
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    response = await client.get(
        f"/api/projects/{project_id}/reports/status",
        params={"format": "xml"},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "format"


async def test_status_report_rejects_a_malformed_date(client, workspace_with_project):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    response = await client.get(
        f"/api/projects/{project_id}/reports/status",
        params={"since": "yesterday"},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"][0]["field"] == "since"
