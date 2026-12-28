"""The container smoke journey — every use case of Taskaty, in order, over real HTTP.

Each check drives the running server the way a team uses the product and asserts the
result with a message that names the use case, so a red run says which feature of the
shipped image broke. The checks share one journey: a later use case builds on the
workspace, project and task the earlier ones created.
"""

from __future__ import annotations

import csv
import io
from datetime import timedelta

from smoke_support import (
    CRITERION_ACCOUNTS,
    CRITERION_ALERTS,
    CRITERION_ANALYTICS,
    CRITERION_COLLABORATION,
    CRITERION_PROJECT,
    CRITERION_RBAC,
    CRITERION_SERVICE,
    CRITERION_TASK,
    CRITERION_TIME,
    CRITERION_WORKFLOW,
    CRITERION_WORKSPACE,
    admin_actor,
    api,
    create_task,
    expect,
    iso,
    notifications,
    register,
    sign_in,
    types_for,
)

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


def test_the_service_reports_healthy(smoke_client):
    response = api(smoke_client, "GET", "/healthz", criterion=CRITERION_SERVICE, status=200)
    body = response.json()
    expect(body["status"] == "ok", CRITERION_SERVICE, "the service reports status ok")
    expect(body["database"] == "ok", CRITERION_SERVICE, "the service reaches its database")
    expect(bool(body.get("version")), CRITERION_SERVICE, "the service reports its version")


def test_accounts_sign_up_sign_in_and_read_the_current_user(smoke_client, journey):
    run = journey.run_id
    journey.owner = register(
        smoke_client,
        email=f"smoke-{run}-morgan@example.com",
        display_name="Morgan Manager",
        criterion=CRITERION_ACCOUNTS,
    )
    journey.member = register(
        smoke_client,
        email=f"smoke-{run}-ada@example.com",
        display_name="Ada Lovelace",
        criterion=CRITERION_ACCOUNTS,
    )
    journey.manager = register(
        smoke_client,
        email=f"smoke-{run}-grace@example.com",
        display_name="Grace Hopper",
        criterion=CRITERION_ACCOUNTS,
    )

    for actor in (journey.owner, journey.member, journey.manager):
        expect(
            bool(actor.token),
            CRITERION_ACCOUNTS,
            f"signing up {actor.display_name} should sign the new account in",
        )
        sign_in(smoke_client, actor, criterion=CRITERION_ACCOUNTS)

    me = api(
        smoke_client,
        "GET",
        "/api/auth/me",
        actor=journey.owner,
        criterion=CRITERION_ACCOUNTS,
        status=200,
    ).json()
    expect(
        me["id"] == journey.owner.id,
        CRITERION_ACCOUNTS,
        "the current user is the account that signed in",
    )
    expect(
        me["email"] == journey.owner.email,
        CRITERION_ACCOUNTS,
        "the current user carries the email it was registered with",
    )
    expect(
        me["display_name"] == "Morgan Manager",
        CRITERION_ACCOUNTS,
        "the current user carries the display name it was registered with",
    )
    expect(me["is_active"] is True, CRITERION_ACCOUNTS, "a new account is active")
    expect(
        "password_hash" not in me,
        CRITERION_ACCOUNTS,
        "the current user never exposes the password hash",
    )


def test_a_workspace_is_created_and_both_members_are_invited(smoke_client, journey):
    owner = journey.require("owner", CRITERION_WORKSPACE)
    member = journey.require("member", CRITERION_WORKSPACE)
    manager = journey.require("manager", CRITERION_WORKSPACE)

    created = api(
        smoke_client,
        "POST",
        "/api/workspaces",
        json={"name": f"Platform {journey.run_id}", "description": "Core platform work"},
        actor=owner,
        criterion=CRITERION_WORKSPACE,
        status=201,
    ).json()
    expect(
        created["role"] == "owner",
        CRITERION_WORKSPACE,
        "the account that creates a workspace is its owner",
    )
    expect(
        created["member_count"] == 1,
        CRITERION_WORKSPACE,
        "a new workspace has its creator as its only member",
    )
    journey.workspace_id = created["id"]

    for invitee, role in ((member, "member"), (manager, "manager")):
        invited = api(
            smoke_client,
            "POST",
            f"/api/workspaces/{journey.workspace_id}/members",
            json={"email": invitee.email, "role": role},
            actor=owner,
            criterion=CRITERION_WORKSPACE,
            status=201,
        ).json()
        expect(
            invited["user_id"] == invitee.id,
            CRITERION_WORKSPACE,
            f"the invitation should add {invitee.display_name} to the workspace",
        )
        expect(
            invited["role"] == role,
            CRITERION_WORKSPACE,
            f"{invitee.display_name} should be invited with the workspace role {role}",
        )

    listed = api(
        smoke_client,
        "GET",
        f"/api/workspaces/{journey.workspace_id}/members",
        actor=owner,
        criterion=CRITERION_WORKSPACE,
        status=200,
    ).json()
    expect(
        listed["total"] == 3,
        CRITERION_WORKSPACE,
        f"the workspace should list its three members, got {listed['total']}",
    )
    roles = {item["user_id"]: item["role"] for item in listed["items"]}
    expect(
        roles == {owner.id: "owner", member.id: "member", manager.id: "manager"},
        CRITERION_WORKSPACE,
        f"the member list should carry the stored role of every member, got {roles}",
    )


def test_a_project_with_a_target_deadline_and_a_milestone_is_created(smoke_client, journey):
    owner = journey.require("owner", CRITERION_PROJECT)
    workspace_id = journey.require("workspace_id", CRITERION_PROJECT)

    deadline = iso(timedelta(days=45))
    project = api(
        smoke_client,
        "POST",
        f"/api/workspaces/{workspace_id}/projects",
        json={
            "name": f"Q1 Platform {journey.run_id}",
            "description": "Deliver the Q1 platform roadmap",
            "target_deadline": deadline,
        },
        actor=owner,
        criterion=CRITERION_PROJECT,
        status=201,
    ).json()
    expect(
        project["workspace_id"] == workspace_id,
        CRITERION_PROJECT,
        "the project belongs to the workspace it was created in",
    )
    expect(
        project["target_deadline"] == deadline,
        CRITERION_PROJECT,
        "the project keeps the target deadline it was created with",
    )
    journey.project_id = project["id"]

    milestone = api(
        smoke_client,
        "POST",
        f"/api/projects/{journey.project_id}/milestones",
        json={"title": "Beta", "target_date": iso(timedelta(days=30))},
        actor=owner,
        criterion=CRITERION_PROJECT,
        status=201,
    ).json()
    expect(
        milestone["title"] == "Beta",
        CRITERION_PROJECT,
        "the milestone keeps the title it was created with",
    )
    journey.milestone_id = milestone["id"]

    detail = api(
        smoke_client,
        "GET",
        f"/api/projects/{journey.project_id}",
        actor=owner,
        criterion=CRITERION_PROJECT,
        status=200,
    ).json()
    expect(
        [item["id"] for item in detail["milestones"]] == [journey.milestone_id],
        CRITERION_PROJECT,
        "the project embeds the milestone it was given",
    )


def test_a_task_carries_its_breakdown_assignees_dependency_and_attachment(
    smoke_client, journey
):
    owner = journey.require("owner", CRITERION_TASK)
    member = journey.require("member", CRITERION_TASK)
    manager = journey.require("manager", CRITERION_TASK)
    project_id = journey.require("project_id", CRITERION_TASK)
    milestone_id = journey.require("milestone_id", CRITERION_TASK)

    prerequisite = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_TASK,
        title="Define the data model",
        priority="high",
        estimate_hours=4,
        milestone_id=milestone_id,
    )
    journey.prerequisite_id = prerequisite["id"]

    due_date = iso(timedelta(days=5))
    start_date = iso(timedelta(days=1))
    task = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_TASK,
        title="Design the board API",
        description="Group tasks by stage, include card metadata",
        priority="high",
        estimate_hours=6,
        start_date=start_date,
        due_date=due_date,
        milestone_id=milestone_id,
        assignee_ids=[member.id, manager.id],
    )
    journey.task_id = task["id"]
    expect(task["status"] == "todo", CRITERION_TASK, "a new task always starts in To Do")
    expect(
        task["description"] == "Group tasks by stage, include card metadata",
        CRITERION_TASK,
        "the task keeps the description it was created with",
    )
    expect(task["priority"] == "high", CRITERION_TASK, "the task keeps its priority")
    expect(task["estimate_hours"] == 6.0, CRITERION_TASK, "the task keeps its hour estimate")
    expect(task["due_date"] == due_date, CRITERION_TASK, "the task keeps its due date")
    expect(task["start_date"] == start_date, CRITERION_TASK, "the task keeps its start date")
    expect(task["milestone_title"] == "Beta", CRITERION_TASK, "the task is linked to its milestone")
    expect(
        {item["id"] for item in task["assignees"]} == {member.id, manager.id},
        CRITERION_TASK,
        "a task can be assigned to several members at once",
    )

    subtask = create_task(
        smoke_client,
        project_id,
        member,
        CRITERION_TASK,
        title="Write the OpenAPI schema",
        parent_task_id=task["id"],
        assignee_ids=[manager.id],
    )
    journey.subtask_id = subtask["id"]
    expect(
        subtask["parent_task_id"] == task["id"],
        CRITERION_TASK,
        "the subtask should point at its parent task",
    )

    linked = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task['id']}/dependencies",
        json={"depends_on_task_id": prerequisite["id"]},
        actor=member,
        criterion=CRITERION_TASK,
        status=201,
    ).json()
    expect(
        [item["id"] for item in linked["prerequisites"]] == [prerequisite["id"]],
        CRITERION_TASK,
        "the task should list the prerequisite it depends on",
    )

    payload = b"column layout: todo | in progress | under review | completed"
    attachment = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("board-wireframe.txt", payload, "text/plain")},
        actor=member,
        criterion=CRITERION_TASK,
        status=201,
    ).json()
    journey.attachment_id = attachment["id"]
    expect(
        attachment["filename"] == "board-wireframe.txt",
        CRITERION_TASK,
        "the attachment keeps its filename",
    )
    expect(
        attachment["size_bytes"] == len(payload),
        CRITERION_TASK,
        "the attachment records its size in bytes",
    )

    stored = api(
        smoke_client,
        "GET",
        f"/api/attachments/{attachment['id']}/content",
        actor=owner,
        criterion=CRITERION_TASK,
        status=200,
    )
    expect(
        stored.content == payload,
        CRITERION_TASK,
        "the uploaded bytes are stored on the container volume and served back",
    )

    detail = api(
        smoke_client,
        "GET",
        f"/api/tasks/{task['id']}",
        actor=owner,
        criterion=CRITERION_TASK,
        status=200,
    ).json()
    expect(
        [item["id"] for item in detail["subtasks"]] == [subtask["id"]],
        CRITERION_TASK,
        "the parent task should embed its subtask",
    )
    expect(
        [item["id"] for item in detail["attachments"]] == [attachment["id"]],
        CRITERION_TASK,
        "the task detail should list the uploaded attachment",
    )
    expect(
        [item["id"] for item in detail["prerequisites"]] == [prerequisite["id"]],
        CRITERION_TASK,
        "the task detail should list its prerequisite",
    )


def test_the_task_moves_through_every_stage_and_the_views_reflect_it(smoke_client, journey):
    owner = journey.require("owner", CRITERION_WORKFLOW)
    member = journey.require("member", CRITERION_WORKFLOW)
    project_id = journey.require("project_id", CRITERION_WORKFLOW)
    task_id = journey.require("task_id", CRITERION_WORKFLOW)
    prerequisite_id = journey.require("prerequisite_id", CRITERION_WORKFLOW)

    for status, label in (
        ("in_progress", "In Progress"),
        ("under_review", "Under Review"),
        ("completed", "Completed"),
    ):
        moved = api(
            smoke_client,
            "PATCH",
            f"/api/tasks/{task_id}/status",
            json={"status": status},
            actor=member,
            criterion=CRITERION_WORKFLOW,
            status=200,
        ).json()
        expect(
            moved["status"] == status,
            CRITERION_WORKFLOW,
            f"the task should move to {label}",
        )

    completed = api(
        smoke_client,
        "GET",
        f"/api/tasks/{task_id}",
        actor=owner,
        criterion=CRITERION_WORKFLOW,
        status=200,
    ).json()
    expect(
        completed["completed_at"] is not None and completed["completed_at"].endswith("Z"),
        CRITERION_WORKFLOW,
        "completing a task records when it was completed",
    )
    expect(
        completed["completed_by"] == member.id,
        CRITERION_WORKFLOW,
        "completing a task records who completed it",
    )

    board = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/board",
        actor=member,
        criterion=CRITERION_WORKFLOW,
        status=200,
    ).json()
    columns = board["columns"]
    expect(
        [column["status"] for column in columns]
        == ["todo", "in_progress", "under_review", "completed"],
        CRITERION_WORKFLOW,
        "the board always shows the four workflow columns in order",
    )
    by_status = {column["status"]: column for column in columns}
    expect(
        by_status["completed"]["count"] == 1,
        CRITERION_WORKFLOW,
        "the completed task should appear in the Completed column",
    )
    expect(
        by_status["todo"]["count"] == 1,
        CRITERION_WORKFLOW,
        "the task that has not started yet stays in the To Do column",
    )
    card = by_status["completed"]["tasks"][0]
    expect(card["id"] == task_id, CRITERION_WORKFLOW, "the card in Completed is the moved task")
    expect(card["status"] == "completed", CRITERION_WORKFLOW, "the card carries the new status")
    expect(card["subtask_count"] == 1, CRITERION_WORKFLOW, "the card counts its subtasks")
    expect(card["attachment_count"] == 1, CRITERION_WORKFLOW, "the card counts its attachments")
    # The card carries the start date the task itself has, so the timeline can place it on
    # a bar. This task was created with a start date, so the card shows that timestamp as
    # it was stored rather than the midnight fallback a task without one gets.
    expect(
        card["start_date"] == completed["start_date"],
        CRITERION_WORKFLOW,
        f"the card in Completed should carry the start date of the task "
        f"({completed['start_date']}), got {card['start_date']}",
    )
    # The task that has not started yet has no start date of its own, and its card still
    # carries one: midnight of the day it was created.
    todo_card = by_status["todo"]["tasks"][0]
    expect(
        todo_card["id"] == prerequisite_id,
        CRITERION_WORKFLOW,
        "the card in To Do is the prerequisite that has not started yet",
    )
    expect(
        todo_card["start_date"].endswith("T00:00:00Z"),
        CRITERION_WORKFLOW,
        "a card for a task without a start date carries midnight of the day it was "
        f"created, so the timeline can place it on a bar, got {todo_card['start_date']}",
    )

    listed = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/tasks",
        params={"view": "list"},
        actor=member,
        criterion=CRITERION_WORKFLOW,
        status=200,
    ).json()
    items = listed["items"]
    expect(
        [item["id"] for item in items] == [task_id, prerequisite_id],
        CRITERION_WORKFLOW,
        "the list view shows the top-level tasks ordered by due date, subtasks inside their card",
    )
    expect(
        items[0]["status"] == "completed",
        CRITERION_WORKFLOW,
        "the list view reflects the status change",
    )

    timeline = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/tasks",
        params={"view": "timeline"},
        actor=member,
        criterion=CRITERION_WORKFLOW,
        status=200,
    ).json()
    expect(
        timeline["items"] == items,
        CRITERION_WORKFLOW,
        "the timeline view returns the same cards as the list view",
    )


def test_a_mention_a_blocker_and_a_quick_approval_notify_the_team(smoke_client, journey):
    owner = journey.require("owner", CRITERION_COLLABORATION)
    member = journey.require("member", CRITERION_COLLABORATION)
    manager = journey.require("manager", CRITERION_COLLABORATION)
    project_id = journey.require("project_id", CRITERION_COLLABORATION)
    milestone_id = journey.require("milestone_id", CRITERION_COLLABORATION)

    task = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_COLLABORATION,
        title="Ship the billing report",
        estimate_hours=8,
        due_date=iso(timedelta(days=4)),
        milestone_id=milestone_id,
        assignee_ids=[member.id],
    )
    journey.collab_task_id = task["id"]

    mention = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@gracehopper can you check the staging credentials?"},
        actor=member,
        criterion=CRITERION_COLLABORATION,
        status=201,
    ).json()
    expect(
        [item["id"] for item in mention["mentions"]] == [manager.id],
        CRITERION_COLLABORATION,
        "the @mention should resolve to the teammate whose handle was written",
    )
    expect(
        mention["author"]["id"] == member.id,
        CRITERION_COLLABORATION,
        "the comment records its author",
    )

    grace_feed = notifications(smoke_client, manager, CRITERION_COLLABORATION)
    expect(
        types_for(grace_feed, task["id"]).count("mention") == 1,
        CRITERION_COLLABORATION,
        "the mentioned teammate should be notified once about the mention",
    )
    author_feed = notifications(smoke_client, member, CRITERION_COLLABORATION)
    expect(
        "mention" not in types_for(author_feed, task["id"]),
        CRITERION_COLLABORATION,
        "the author of a comment is never notified about their own mention",
    )

    blocker = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": BLOCKER_BODY, "is_blocker": True},
        actor=member,
        criterion=CRITERION_COLLABORATION,
        status=201,
    ).json()
    expect(
        blocker["is_blocker"] is True,
        CRITERION_COLLABORATION,
        "the comment is flagged as a blocker",
    )

    detail = api(
        smoke_client,
        "GET",
        f"/api/tasks/{task['id']}",
        actor=owner,
        criterion=CRITERION_COLLABORATION,
        status=200,
    ).json()
    expect(
        detail["has_blocker"] is True,
        CRITERION_COLLABORATION,
        "the task reports that it is blocked",
    )
    expect(
        detail["comment_count"] == 2,
        CRITERION_COLLABORATION,
        "the task counts both comments",
    )

    api(
        smoke_client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "under_review"},
        actor=member,
        criterion=CRITERION_COLLABORATION,
        status=200,
    )
    approved = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task['id']}/approve",
        json={"note": "Nice work"},
        actor=manager,
        criterion=CRITERION_COLLABORATION,
        status=200,
    ).json()
    expect(
        approved["status"] == "completed",
        CRITERION_COLLABORATION,
        "a quick approval completes the task",
    )
    expect(
        approved["completed_by"] == manager.id,
        CRITERION_COLLABORATION,
        "an approval records the reviewer who completed the task",
    )

    for actor in (member, owner):
        feed = notifications(smoke_client, actor, CRITERION_COLLABORATION)
        expect(
            types_for(feed, task["id"]).count("approval_recorded") == 1,
            CRITERION_COLLABORATION,
            f"{actor.display_name} should be notified that the task was approved",
        )
    reviewer_feed = notifications(smoke_client, manager, CRITERION_COLLABORATION)
    expect(
        "approval_recorded" not in types_for(reviewer_feed, task["id"]),
        CRITERION_COLLABORATION,
        "the reviewer is not notified about their own approval",
    )


def test_a_manual_entry_and_the_timer_are_recorded_on_the_task(smoke_client, journey):
    owner = journey.require("owner", CRITERION_TIME)
    member = journey.require("member", CRITERION_TIME)
    task_id = journey.require("task_id", CRITERION_TIME)

    manual = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task_id}/time-entries",
        json={"hours": 2.5, "note": "Paired on the board API"},
        actor=member,
        criterion=CRITERION_TIME,
        status=201,
    ).json()
    expect(manual["hours"] == 2.5, CRITERION_TIME, "the manual entry keeps its hours")
    expect(manual["source"] == "manual", CRITERION_TIME, "a manual entry is marked as manual")
    expect(
        manual["user"]["id"] == member.id,
        CRITERION_TIME,
        "the entry records who logged the time",
    )

    started = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task_id}/timer/start",
        actor=member,
        criterion=CRITERION_TIME,
        status=201,
    ).json()
    expect(started["stopped_at"] is None, CRITERION_TIME, "a started timer is running")

    active = api(
        smoke_client,
        "GET",
        "/api/timers/active",
        actor=member,
        criterion=CRITERION_TIME,
        status=200,
    ).json()
    expect(
        active["timer"] is not None and active["timer"]["id"] == started["id"],
        CRITERION_TIME,
        "the running timer is the active timer of its owner",
    )

    stopped = api(
        smoke_client,
        "POST",
        f"/api/tasks/{task_id}/timer/stop",
        actor=member,
        criterion=CRITERION_TIME,
        status=200,
    ).json()
    timer_entry = stopped["time_entry"]
    expect(
        stopped["timer"]["stopped_at"].endswith("Z"),
        CRITERION_TIME,
        "stopping a timer records when it stopped",
    )
    expect(
        timer_entry["source"] == "timer",
        CRITERION_TIME,
        "stopping a timer writes a time entry marked as a timer entry",
    )
    expect(timer_entry["hours"] >= 0.01, CRITERION_TIME, "a stopped timer logs at least 0.01 hours")

    idle = api(
        smoke_client,
        "GET",
        "/api/timers/active",
        actor=member,
        criterion=CRITERION_TIME,
        status=200,
    ).json()
    expect(idle["timer"] is None, CRITERION_TIME, "no timer is running after it was stopped")

    expected_total = round(2.5 + timer_entry["hours"], 2)
    entries = api(
        smoke_client,
        "GET",
        f"/api/tasks/{task_id}/time-entries",
        actor=member,
        criterion=CRITERION_TIME,
        status=200,
    ).json()
    expect(entries["total"] == 2, CRITERION_TIME, "the task has two time entries")
    expect(
        entries["total_hours"] == expected_total,
        CRITERION_TIME,
        f"the task should report {expected_total} logged hours, got {entries['total_hours']}",
    )

    detail = api(
        smoke_client,
        "GET",
        f"/api/tasks/{task_id}",
        actor=owner,
        criterion=CRITERION_TIME,
        status=200,
    ).json()
    expect(
        detail["logged_hours"] == expected_total,
        CRITERION_TIME,
        "the task detail reports the same total logged hours",
    )
    journey.logged_total = expected_total


def test_the_deadline_alert_sweep_reminds_notifies_and_is_idempotent(smoke_client, journey):
    owner = journey.require("owner", CRITERION_ALERTS)
    member = journey.require("member", CRITERION_ALERTS)
    manager = journey.require("manager", CRITERION_ALERTS)
    project_id = journey.require("project_id", CRITERION_ALERTS)

    due_soon = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_ALERTS,
        title="Prepare the release notes",
        estimate_hours=30,
        due_date=iso(timedelta(hours=6)),
        assignee_ids=[member.id, manager.id],
    )
    past_due = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_ALERTS,
        title="Fix the login redirect",
        estimate_hours=20,
        due_date=iso(timedelta(days=-2)),
        assignee_ids=[member.id],
    )
    about_to_be_late = create_task(
        smoke_client,
        project_id,
        owner,
        CRITERION_ALERTS,
        title="Patch the export endpoint",
        due_date=iso(timedelta(hours=1)),
        assignee_ids=[member.id],
    )
    journey.due_soon_id = due_soon["id"]
    journey.past_due_id = past_due["id"]
    journey.about_to_be_late_id = about_to_be_late["id"]

    expect(
        past_due["is_overdue"] is True,
        CRITERION_ALERTS,
        "a task created with a past due date is overdue",
    )
    expect(
        about_to_be_late["is_overdue"] is False,
        CRITERION_ALERTS,
        "a task that is not due yet is not overdue",
    )

    # A blocker on the past-due task, so the status report has an open blocker to show.
    api(
        smoke_client,
        "POST",
        f"/api/tasks/{past_due['id']}/comments",
        json={"body": BLOCKER_BODY, "is_blocker": True},
        actor=member,
        criterion=CRITERION_ALERTS,
        status=201,
    )

    admin = admin_actor(smoke_client, CRITERION_ALERTS)
    run_at = iso(timedelta(hours=2))
    first = api(
        smoke_client,
        "POST",
        "/api/jobs/deadline-alerts",
        json={"now": run_at},
        actor=admin,
        criterion=CRITERION_ALERTS,
        status=200,
    ).json()
    # The running server sweeps for deadline alerts on its own timer as well, so a reminder
    # or an overdue notification this run expects can already exist when the sweep below
    # runs; the sweep then reports it as a skipped duplicate instead of creating it. Either
    # way it has to account for the two reminders (both assignees of the task due soon) and
    # the four overdue notifications (the workspace owner and manager for each of the two
    # overdue tasks), and the checks below prove every recipient ends up with exactly one.
    accounted = (
        first["reminders_created"]
        + first["overdue_notifications_created"]
        + first["skipped_duplicates"]
    )
    expect(
        accounted >= 6,
        CRITERION_ALERTS,
        "the sweep should account for the two reminders and the four overdue notifications "
        f"of the task due soon and the two overdue tasks, got {accounted}",
    )
    expect(first["ran_at"].endswith("Z"), CRITERION_ALERTS, "the run reports when it ran")

    for actor in (member, manager):
        feed = notifications(smoke_client, actor, CRITERION_ALERTS)
        expect(
            types_for(feed, due_soon["id"]).count("deadline_reminder") == 1,
            CRITERION_ALERTS,
            f"{actor.display_name} should get one deadline reminder for the task due soon",
        )

    for actor in (owner, manager):
        feed = notifications(smoke_client, actor, CRITERION_ALERTS)
        expect(
            types_for(feed, past_due["id"]).count("overdue") == 1,
            CRITERION_ALERTS,
            f"{actor.display_name} should be notified that the past-due task is overdue",
        )
        expect(
            types_for(feed, about_to_be_late["id"]).count("overdue") == 1,
            CRITERION_ALERTS,
            f"{actor.display_name} should be notified that the newly late task is overdue",
        )

    detail = api(
        smoke_client,
        "GET",
        f"/api/tasks/{about_to_be_late['id']}",
        actor=member,
        criterion=CRITERION_ALERTS,
        status=200,
    ).json()
    expect(
        detail["is_overdue"] is True,
        CRITERION_ALERTS,
        "the sweep flags the task that went past its due date",
    )

    second = api(
        smoke_client,
        "POST",
        "/api/jobs/deadline-alerts",
        json={"now": run_at},
        actor=admin,
        criterion=CRITERION_ALERTS,
        status=200,
    ).json()
    expect(
        second["reminders_created"] == 0,
        CRITERION_ALERTS,
        "a second run of the sweep creates no new reminder",
    )
    expect(
        second["overdue_flagged"] == 0,
        CRITERION_ALERTS,
        "a second run of the sweep flags no task twice",
    )
    expect(
        second["overdue_notifications_created"] == 0,
        CRITERION_ALERTS,
        "a second run of the sweep creates no new overdue notification",
    )
    expect(
        second["skipped_duplicates"] >= 6,
        CRITERION_ALERTS,
        "a second run skips the two reminders and the four overdue notifications it already "
        f"sent, got {second['skipped_duplicates']}",
    )

    member_feed = notifications(smoke_client, member, CRITERION_ALERTS)
    expect(
        types_for(member_feed, due_soon["id"]).count("deadline_reminder") == 1,
        CRITERION_ALERTS,
        "the assignee still has exactly one reminder after the second run",
    )
    owner_feed = notifications(smoke_client, owner, CRITERION_ALERTS)
    expect(
        types_for(owner_feed).count("overdue") == 2,
        CRITERION_ALERTS,
        "the workspace owner still has exactly one overdue notification per overdue task",
    )


def test_the_analytics_and_the_status_report_describe_the_project(smoke_client, journey):
    owner = journey.require("owner", CRITERION_ANALYTICS)
    member = journey.require("member", CRITERION_ANALYTICS)
    manager = journey.require("manager", CRITERION_ANALYTICS)
    project_id = journey.require("project_id", CRITERION_ANALYTICS)
    milestone_id = journey.require("milestone_id", CRITERION_ANALYTICS)
    task_id = journey.require("task_id", CRITERION_ANALYTICS)
    collab_task_id = journey.require("collab_task_id", CRITERION_ANALYTICS)
    past_due_id = journey.require("past_due_id", CRITERION_ANALYTICS)
    logged_total = journey.require("logged_total", CRITERION_ANALYTICS)

    workload = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/analytics/workload",
        actor=owner,
        criterion=CRITERION_ANALYTICS,
        status=200,
    ).json()
    expect(
        workload["project_id"] == project_id,
        CRITERION_ANALYTICS,
        "the workload report is scoped to the project it was requested for",
    )
    members = {item["user_id"]: item for item in workload["members"]}
    expect(
        set(members) == {owner.id, member.id, manager.id},
        CRITERION_ANALYTICS,
        "the workload report lists every member of the workspace",
    )

    ada = members[member.id]
    expect(ada["active_task_count"] == 3, CRITERION_ANALYTICS, "Ada has three open tasks")
    expect(
        ada["assigned_estimated_hours"] == 50.0,
        CRITERION_ANALYTICS,
        f"Ada's open tasks add up to 50 estimated hours, got {ada['assigned_estimated_hours']}",
    )
    expect(
        ada["weekly_capacity_hours"] == 40.0,
        CRITERION_ANALYTICS,
        "Ada's weekly capacity is the default 40 hours",
    )
    expect(
        ada["capacity_ratio"] == 1.25,
        CRITERION_ANALYTICS,
        f"Ada's capacity ratio should be 1.25, got {ada['capacity_ratio']}",
    )
    expect(
        ada["over_capacity"] is True,
        CRITERION_ANALYTICS,
        "Ada is committed beyond one week of capacity",
    )

    grace = members[manager.id]
    expect(grace["active_task_count"] == 2, CRITERION_ANALYTICS, "Grace has two open tasks")
    expect(
        grace["assigned_estimated_hours"] == 30.0,
        CRITERION_ANALYTICS,
        f"Grace's open tasks add up to 30 estimated hours, got {grace['assigned_estimated_hours']}",
    )
    expect(
        grace["capacity_ratio"] == 0.75,
        CRITERION_ANALYTICS,
        f"Grace's capacity ratio should be 0.75, got {grace['capacity_ratio']}",
    )
    expect(
        grace["over_capacity"] is False,
        CRITERION_ANALYTICS,
        "Grace is within her weekly capacity",
    )

    morgan = members[owner.id]
    expect(morgan["active_task_count"] == 0, CRITERION_ANALYTICS, "Morgan has no open tasks")
    expect(
        morgan["capacity_ratio"] == 0.0,
        CRITERION_ANALYTICS,
        "an idle member has a capacity ratio of 0",
    )

    velocity = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/analytics/velocity",
        params={"period": "week", "buckets": 4},
        actor=owner,
        criterion=CRITERION_ANALYTICS,
        status=200,
    ).json()
    expect(velocity["period"] == "week", CRITERION_ANALYTICS, "the report echoes the period")
    expect(
        len(velocity["buckets"]) == 4,
        CRITERION_ANALYTICS,
        "the report has one bucket per requested week",
    )
    expect(
        velocity["project"]["completed_total"] == 2,
        CRITERION_ANALYTICS,
        "two tasks were completed inside the window",
    )
    expect(
        velocity["project"]["pending_total"] == 5,
        CRITERION_ANALYTICS,
        "five tasks are still open at the end of the window",
    )
    expect(
        velocity["project"]["average_completed_per_bucket"] == 0.5,
        CRITERION_ANALYTICS,
        "two completions over four weeks average 0.5 per bucket",
    )

    milestones = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/analytics/milestones",
        actor=owner,
        criterion=CRITERION_ANALYTICS,
        status=200,
    ).json()
    entries = {item["milestone_id"]: item for item in milestones["milestones"]}
    expect(
        milestone_id in entries,
        CRITERION_ANALYTICS,
        "the milestone report lists the project's milestone",
    )
    beta = entries[milestone_id]
    expect(beta["title"] == "Beta", CRITERION_ANALYTICS, "the milestone report names the milestone")
    expect(beta["task_count"] == 4, CRITERION_ANALYTICS, "four tasks belong to the milestone")
    expect(
        beta["completed_task_count"] == 2,
        CRITERION_ANALYTICS,
        "two of the milestone's tasks are completed",
    )
    expect(
        beta["completion_percent"] == 73.7,
        CRITERION_ANALYTICS,
        f"the milestone is 73.7% complete, got {beta['completion_percent']}",
    )
    expect(
        beta["estimated_hours"] == 18.0,
        CRITERION_ANALYTICS,
        "the milestone estimates 18 hours",
    )
    expect(
        beta["logged_hours"] == logged_total,
        CRITERION_ANALYTICS,
        f"the milestone reports {logged_total} logged hours, got {beta['logged_hours']}",
    )

    report = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/reports/status",
        actor=owner,
        criterion=CRITERION_ANALYTICS,
        status=200,
    ).json()
    expect(
        report["project_id"] == project_id,
        CRITERION_ANALYTICS,
        "the status report is scoped to the project it was requested for",
    )
    summary = report["summary"]
    expect(summary["completed_count"] == 2, CRITERION_ANALYTICS, "two tasks were completed")
    expect(summary["delayed_count"] == 1, CRITERION_ANALYTICS, "one task is past its due date")
    expect(
        summary["blocker_count"] == 1,
        CRITERION_ANALYTICS,
        "one blocker is open on an unfinished task",
    )
    expect(
        summary["total_estimated_hours"] == 68.0,
        CRITERION_ANALYTICS,
        f"the project estimates 68 hours in total, got {summary['total_estimated_hours']}",
    )
    expect(
        summary["total_logged_hours"] == logged_total,
        CRITERION_ANALYTICS,
        f"the project reports {logged_total} logged hours, got {summary['total_logged_hours']}",
    )
    expect(
        [row["task_id"] for row in report["completed"]] == [task_id, collab_task_id],
        CRITERION_ANALYTICS,
        "the completed section lists both completed tasks in completion order",
    )
    expect(
        report["delayed"][0]["task_id"] == past_due_id,
        CRITERION_ANALYTICS,
        "the delayed section lists the past-due task",
    )
    expect(
        report["delayed"][0]["days_overdue"] == 2,
        CRITERION_ANALYTICS,
        "the past-due task is two days overdue",
    )
    expect(
        report["blockers"][0]["task_id"] == past_due_id,
        CRITERION_ANALYTICS,
        "the blocker belongs to the unfinished task",
    )

    export = api(
        smoke_client,
        "GET",
        f"/api/projects/{project_id}/reports/status",
        params={"format": "csv"},
        actor=owner,
        criterion=CRITERION_ANALYTICS,
        status=200,
    )
    expect(
        export.headers["content-type"].startswith("text/csv"),
        CRITERION_ANALYTICS,
        "the export is served as text/csv",
    )
    disposition = export.headers["content-disposition"]
    expect(
        disposition.startswith('attachment; filename="taskaty-status-'),
        CRITERION_ANALYTICS,
        f"the export is a downloadable file named after the project, got {disposition}",
    )
    expect(disposition.endswith('.csv"'), CRITERION_ANALYTICS, "the export filename ends in .csv")

    raw = export.content
    expect(raw.startswith(b"\xef\xbb\xbf"), CRITERION_ANALYTICS, "the CSV starts with a UTF-8 BOM")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    expect(rows[0] == CSV_HEADER, CRITERION_ANALYTICS, f"the CSV header is fixed, got {rows[0]}")
    expect(
        [row[0] for row in rows[1:]] == ["completed", "completed", "delayed", "blocker"],
        CRITERION_ANALYTICS,
        "the CSV emits the completed, delayed and blocker sections in that order",
    )
    completed_row = dict(zip(CSV_HEADER, rows[1], strict=True))
    expect(
        completed_row["task_id"] == task_id,
        CRITERION_ANALYTICS,
        "the first completed CSV row is the task moved through the workflow",
    )
    expect(
        completed_row["milestone"] == "Beta",
        CRITERION_ANALYTICS,
        "the CSV row names the task's milestone",
    )
    delayed_row = dict(zip(CSV_HEADER, rows[3], strict=True))
    expect(
        delayed_row["task_id"] == past_due_id,
        CRITERION_ANALYTICS,
        "the delayed CSV row is the past-due task",
    )
    expect(
        delayed_row["detail"] == "2",
        CRITERION_ANALYTICS,
        "the delayed row carries the days overdue",
    )
    blocker_row = dict(zip(CSV_HEADER, rows[4], strict=True))
    expect(
        blocker_row["detail"] == BLOCKER_BODY,
        CRITERION_ANALYTICS,
        "the blocker row carries the comment body",
    )


def test_a_plain_member_is_denied_manager_only_actions(smoke_client, journey):
    member = journey.require("member", CRITERION_RBAC)
    workspace_id = journey.require("workspace_id", CRITERION_RBAC)
    project_id = journey.require("project_id", CRITERION_RBAC)
    task_id = journey.require("task_id", CRITERION_RBAC)

    for path in (
        f"/api/projects/{project_id}/analytics/workload",
        f"/api/projects/{project_id}/analytics/velocity",
        f"/api/projects/{project_id}/analytics/milestones",
        f"/api/projects/{project_id}/reports/status",
    ):
        denied = api(
            smoke_client,
            "GET",
            path,
            actor=member,
            criterion=CRITERION_RBAC,
            status=403,
        )
        expect(
            denied.json()["error"]["code"] == "forbidden",
            CRITERION_RBAC,
            f"{path} should answer 403 with the code forbidden",
        )

    denied = api(
        smoke_client,
        "POST",
        f"/api/workspaces/{workspace_id}/projects",
        json={"name": "Not allowed"},
        actor=member,
        criterion=CRITERION_RBAC,
        status=403,
    )
    expect(
        denied.json()["error"]["code"] == "forbidden",
        CRITERION_RBAC,
        "creating a project is a manager-only action",
    )
    api(
        smoke_client,
        "POST",
        f"/api/workspaces/{workspace_id}/members",
        json={"email": member.email, "role": "member"},
        actor=member,
        criterion=CRITERION_RBAC,
        status=403,
    )
    api(
        smoke_client,
        "GET",
        "/api/users",
        actor=member,
        criterion=CRITERION_RBAC,
        status=403,
    )

    # The same member can still do the day-to-day work.
    api(
        smoke_client,
        "POST",
        f"/api/tasks/{task_id}/comments",
        json={"body": "On it"},
        actor=member,
        criterion=CRITERION_RBAC,
        status=201,
    )
