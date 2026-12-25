"""Scenario 5 — progress tracking.

Assert the team analytics dashboard data for a seeded project: individual workload with
its capacity ratio, completion and velocity metrics over a period, milestone progress
percentages, and the exportable CSV status report.
"""

from __future__ import annotations

import csv
import io
from datetime import timedelta

from support import CRITERION_5, api, create_task, expect, iso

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

BLOCKER_BODY = "Blocked on the staging credentials"


async def _seed_project(client, team) -> dict:
    """Seed the project with the work the analytics dashboard reports on."""
    in_flight = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_5,
        title="Design the board API",
        priority="high",
        estimate_hours=20,
        milestone_id=team.milestone_id,
        due_date=iso(timedelta(days=3)),
        assignee_ids=[team.member.id],
    )
    await api(
        client,
        "PATCH",
        f"/api/tasks/{in_flight['id']}/status",
        json={"status": "in_progress"},
        actor=team.member,
        criterion=CRITERION_5,
        status=200,
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{in_flight['id']}/time-entries",
        json={"hours": 4, "note": "Board layout"},
        actor=team.member,
        criterion=CRITERION_5,
        status=201,
    )

    shipped = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_5,
        title="Build the board UI",
        estimate_hours=12,
        milestone_id=team.milestone_id,
        due_date=iso(timedelta(days=5)),
        assignee_ids=[team.member.id, team.manager.id],
    )
    await api(
        client,
        "PATCH",
        f"/api/tasks/{shipped['id']}/status",
        json={"status": "completed"},
        actor=team.manager,
        criterion=CRITERION_5,
        status=200,
    )

    late = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_5,
        title="Ship the status report",
        priority="high",
        estimate_hours=8,
        milestone_id=team.milestone_id,
        due_date=iso(timedelta(days=-2)),
        assignee_ids=[team.manager.id],
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{late['id']}/comments",
        json={"body": BLOCKER_BODY, "is_blocker": True},
        actor=team.member,
        criterion=CRITERION_5,
        status=201,
    )

    notes = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_5,
        title="Write the release notes",
        estimate_hours=4,
        due_date=iso(timedelta(days=10)),
        assignee_ids=[team.manager.id],
    )
    migration = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_5,
        title="Migrate the analytics queries",
        estimate_hours=30,
        due_date=iso(timedelta(days=20)),
        assignee_ids=[team.member.id],
    )
    return {
        "in_flight": in_flight,
        "shipped": shipped,
        "late": late,
        "notes": notes,
        "migration": migration,
    }


async def test_workload_reports_each_members_capacity_ratio(client, team):
    seeded = await _seed_project(client, team)
    response = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/analytics/workload",
        actor=team.owner,
        criterion=CRITERION_5,
        status=200,
    )
    body = response.json()
    expect(
        body["project_id"] == team.project_id,
        CRITERION_5,
        "the workload report is scoped to the project it was requested for",
    )
    members = {item["user_id"]: item for item in body["members"]}

    # The member with 50 estimated hours of open work against a 40 hour week.
    ada = members[team.member.id]
    expect(ada["active_task_count"] == 2, CRITERION_5, "Ada has two open tasks")
    expect(
        ada["assigned_estimated_hours"] == 50.0,
        CRITERION_5,
        "Ada's open tasks add up to 50 estimated hours",
    )
    expect(ada["logged_hours"] == 4.0, CRITERION_5, "Ada logged 4 hours on her open work")
    expect(
        ada["remaining_estimated_hours"] == 46.0,
        CRITERION_5,
        "Ada has 46 estimated hours of open work left",
    )
    expect(
        ada["weekly_capacity_hours"] == 40.0,
        CRITERION_5,
        "Ada's weekly capacity is the default 40 hours",
    )
    expect(
        ada["capacity_ratio"] == 1.25,
        CRITERION_5,
        f"Ada's capacity ratio should be 1.25, got {ada['capacity_ratio']}",
    )
    expect(ada["over_capacity"] is True, CRITERION_5, "Ada is committed beyond one week of capacity")
    expect(
        [item["task_id"] for item in ada["upcoming_deadlines"]] == [seeded["in_flight"]["id"]],
        CRITERION_5,
        "only the task due within the upcoming window is listed for Ada",
    )
    expect(
        ada["upcoming_deadlines"][0]["days_until_due"] == 3,
        CRITERION_5,
        "the upcoming deadline reports how many days are left",
    )

    # The member with 12 estimated hours of open work.
    grace = members[team.manager.id]
    expect(grace["active_task_count"] == 2, CRITERION_5, "Grace has two open tasks")
    expect(
        grace["assigned_estimated_hours"] == 12.0,
        CRITERION_5,
        "Grace's open tasks add up to 12 estimated hours",
    )
    expect(grace["capacity_ratio"] == 0.3, CRITERION_5, "Grace's capacity ratio should be 0.3")
    expect(grace["over_capacity"] is False, CRITERION_5, "Grace is within her weekly capacity")
    expect(
        grace["upcoming_deadlines"] == [],
        CRITERION_5,
        "Grace has no open task due inside the upcoming window",
    )

    # A member with no tasks is still listed, so a manager can see who is idle.
    morgan = members[team.owner.id]
    expect(morgan["active_task_count"] == 0, CRITERION_5, "Morgan has no open tasks")
    expect(morgan["capacity_ratio"] == 0.0, CRITERION_5, "an idle member has a capacity ratio of 0")

    expect(
        [item["user_id"] for item in body["members"]]
        == [team.member.id, team.manager.id, team.owner.id],
        CRITERION_5,
        "members are ordered by capacity ratio, then display name",
    )


async def test_velocity_reports_completion_over_a_period(client, team):
    await _seed_project(client, team)
    response = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/analytics/velocity",
        params={"period": "week", "buckets": 4},
        actor=team.owner,
        criterion=CRITERION_5,
        status=200,
    )
    body = response.json()
    expect(body["period"] == "week", CRITERION_5, "the report echoes the requested period")
    expect(len(body["buckets"]) == 4, CRITERION_5, "the report has one bucket per requested week")
    expect(
        body["from"] == body["buckets"][0]["bucket_start"],
        CRITERION_5,
        "the window starts at the first bucket",
    )
    expect(
        body["project"]["completed_total"] == 1,
        CRITERION_5,
        "one task was completed inside the window",
    )
    expect(
        body["project"]["pending_total"] == 4,
        CRITERION_5,
        "four tasks are still open at the end of the window",
    )
    expect(
        body["project"]["average_completed_per_bucket"] == 0.25,
        CRITERION_5,
        "one completion over four weeks averages 0.25 per bucket",
    )

    last = body["buckets"][-1]
    expect(last["completed_count"] == 1, CRITERION_5, "the current week holds the completion")
    expect(last["pending_count"] == 4, CRITERION_5, "the current week holds the open backlog")

    members = {item["user_id"]: item for item in body["members"]}
    expect(
        members[team.member.id]["completed_total"] == 1,
        CRITERION_5,
        "Ada completed one task in the window",
    )
    expect(
        members[team.member.id]["pending_total"] == 2,
        CRITERION_5,
        "Ada still has two open tasks",
    )
    expect(
        members[team.manager.id]["completed_total"] == 1,
        CRITERION_5,
        "Grace shares the completed task, so her series counts it too",
    )
    expect(
        members[team.manager.id]["pending_total"] == 2,
        CRITERION_5,
        "Grace still has two open tasks",
    )


async def test_milestone_progress_weights_estimates_and_logged_hours(client, team):
    await _seed_project(client, team)
    response = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/analytics/milestones",
        actor=team.owner,
        criterion=CRITERION_5,
        status=200,
    )
    entries = {item["milestone_id"]: item for item in response.json()["milestones"]}
    entry = entries[team.milestone_id]
    expect(entry["title"] == "Beta", CRITERION_5, "the milestone report names the milestone")
    expect(entry["task_count"] == 3, CRITERION_5, "three tasks belong to the milestone")
    expect(
        entry["completed_task_count"] == 1,
        CRITERION_5,
        "one of the milestone's tasks is completed",
    )
    expect(entry["total_weight"] == 40.0, CRITERION_5, "the milestone weighs 40 estimated hours")
    expect(
        entry["weighted_progress"] == 14.0,
        CRITERION_5,
        "the completed task scores its full weight and the task in flight half of its logged effort",
    )
    expect(
        entry["completion_percent"] == 35.0,
        CRITERION_5,
        f"the milestone is 35.0% complete, got {entry['completion_percent']}",
    )
    expect(entry["estimated_hours"] == 40.0, CRITERION_5, "the milestone estimates 40 hours")
    expect(entry["logged_hours"] == 4.0, CRITERION_5, "4 hours are logged against the milestone")
    expect(
        entry["is_overdue"] is False,
        CRITERION_5,
        "a milestone whose target date is ahead is not overdue",
    )


async def test_status_report_and_csv_export(client, team):
    seeded = await _seed_project(client, team)
    response = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/reports/status",
        actor=team.owner,
        criterion=CRITERION_5,
        status=200,
    )
    body = response.json()
    expect(body["project_name"] == "Q1 Platform", CRITERION_5, "the report names the project")
    expect(
        body["window"]["since"] < body["window"]["until"],
        CRITERION_5,
        "the report covers a window that ends now",
    )

    summary = body["summary"]
    expect(summary["completed_count"] == 1, CRITERION_5, "one task was completed in the window")
    expect(summary["delayed_count"] == 1, CRITERION_5, "one task is past its due date")
    expect(summary["blocker_count"] == 1, CRITERION_5, "one blocker is open on an unfinished task")
    expect(
        summary["total_estimated_hours"] == 74.0,
        CRITERION_5,
        "the project estimates 74 hours in total",
    )
    expect(summary["total_logged_hours"] == 4.0, CRITERION_5, "4 hours are logged in total")

    completed = body["completed"][0]
    expect(
        completed["task_id"] == seeded["shipped"]["id"],
        CRITERION_5,
        "the completed section lists the shipped task",
    )
    expect(completed["milestone"] == "Beta", CRITERION_5, "the row names the task's milestone")
    expect(
        completed["assignees"] == ["Ada Lovelace", "Grace Hopper"],
        CRITERION_5,
        "the row lists the assignees ordered by display name",
    )
    expect(completed["logged_hours"] == 0.0, CRITERION_5, "no time was logged on the shipped task")

    delayed = body["delayed"][0]
    expect(
        delayed["task_id"] == seeded["late"]["id"],
        CRITERION_5,
        "the delayed section lists the past-due task",
    )
    expect(delayed["days_overdue"] == 2, CRITERION_5, "the task is two days overdue")
    expect(delayed["status"] == "todo", CRITERION_5, "the delayed row carries the current status")
    expect(delayed["priority"] == "high", CRITERION_5, "the delayed row carries the priority")

    blocker = body["blockers"][0]
    expect(
        blocker["task_id"] == seeded["late"]["id"],
        CRITERION_5,
        "the blocker belongs to the unfinished task",
    )
    expect(blocker["author"] == "Ada Lovelace", CRITERION_5, "the blocker names its author")
    expect(blocker["body"] == BLOCKER_BODY, CRITERION_5, "the blocker carries the comment body")

    # The same report is exportable as a CSV status report.
    export = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/reports/status",
        params={"format": "csv"},
        actor=team.owner,
        criterion=CRITERION_5,
        status=200,
    )
    expect(
        export.headers["content-type"].startswith("text/csv"),
        CRITERION_5,
        "the export is served as text/csv",
    )
    disposition = export.headers["content-disposition"]
    expect(
        disposition.startswith('attachment; filename="taskaty-status-q1-platform-'),
        CRITERION_5,
        f"the export is a downloadable file named after the project, got {disposition}",
    )
    expect(disposition.endswith('.csv"'), CRITERION_5, "the export filename ends in .csv")

    raw = export.content
    expect(raw.startswith(b"\xef\xbb\xbf"), CRITERION_5, "the CSV starts with a UTF-8 BOM")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    expect(rows[0] == CSV_HEADER, CRITERION_5, f"the CSV header is fixed, got {rows[0]}")
    expect(
        [row[0] for row in rows[1:]] == ["completed", "delayed", "blocker"],
        CRITERION_5,
        "the CSV emits the completed, delayed and blocker sections in that order",
    )

    completed_row = dict(zip(CSV_HEADER, rows[1], strict=True))
    expect(
        completed_row["task_id"] == seeded["shipped"]["id"],
        CRITERION_5,
        "the completed CSV row is the shipped task",
    )
    expect(completed_row["status"] == "completed", CRITERION_5, "the completed row says completed")
    expect(
        completed_row["assignees"] == "Ada Lovelace;Grace Hopper",
        CRITERION_5,
        "the CSV joins the assignees with a semicolon",
    )
    expect(completed_row["estimate_hours"] == "12.00", CRITERION_5, "hours use two decimals")
    expect(completed_row["logged_hours"] == "0.00", CRITERION_5, "logged hours use two decimals")
    expect(completed_row["milestone"] == "Beta", CRITERION_5, "the row names the milestone")
    expect(completed_row["detail"] == "", CRITERION_5, "a completed row has no detail")

    delayed_row = dict(zip(CSV_HEADER, rows[2], strict=True))
    expect(
        delayed_row["task_id"] == seeded["late"]["id"],
        CRITERION_5,
        "the delayed CSV row is the past-due task",
    )
    expect(delayed_row["detail"] == "2", CRITERION_5, "the delayed row carries the days overdue")
    expect(delayed_row["completed_at"] == "", CRITERION_5, "a delayed row has no completion time")

    blocker_row = dict(zip(CSV_HEADER, rows[3], strict=True))
    expect(
        blocker_row["task_id"] == seeded["late"]["id"],
        CRITERION_5,
        "the blocker CSV row points at the task it blocks",
    )
    expect(blocker_row["detail"] == BLOCKER_BODY, CRITERION_5, "the blocker row carries the comment")
