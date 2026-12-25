"""Scenario 2 — task creation, assignment and the agile workflow.

Break an objective into tasks and subtasks, multi-assign, set priority, estimate hours
and a due date, link a dependency, upload an attachment, then move the task through
To Do -> In Progress -> Under Review -> Completed and assert the notifications and the
board, list and timeline views.
"""

from __future__ import annotations

from datetime import timedelta

from support import CRITERION_2, api, create_task, expect, iso, notifications, types_for


async def test_a_task_is_broken_down_assigned_and_linked(client, team):
    due_date = iso(timedelta(days=5))
    start_date = iso(timedelta(days=1))

    prerequisite = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_2,
        title="Define the data model",
        priority="high",
        estimate_hours=4,
        milestone_id=team.milestone_id,
    )

    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_2,
        title="Design the board API",
        description="Group tasks by stage, include card metadata",
        priority="high",
        estimate_hours=6,
        start_date=start_date,
        due_date=due_date,
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id, team.manager.id],
    )
    expect(task["status"] == "todo", CRITERION_2, "a new task always starts in To Do")
    expect(task["priority"] == "high", CRITERION_2, "the task keeps the priority it was created with")
    expect(task["estimate_hours"] == 6.0, CRITERION_2, "the task keeps its hour estimate")
    expect(task["due_date"] == due_date, CRITERION_2, "the task keeps its due date")
    expect(task["start_date"] == start_date, CRITERION_2, "the task keeps its start date")
    expect(task["milestone_title"] == "Beta", CRITERION_2, "the task is linked to its milestone")
    expect(
        {item["id"] for item in task["assignees"]} == {team.member.id, team.manager.id},
        CRITERION_2,
        "a task can be assigned to several members at once",
    )

    # The objective is broken down into a subtask, which inherits the parent's milestone.
    subtask = await create_task(
        client,
        team.project_id,
        team.member,
        CRITERION_2,
        title="Write the OpenAPI schema",
        parent_task_id=task["id"],
        assignee_ids=[team.manager.id],
    )
    expect(
        subtask["parent_task_id"] == task["id"],
        CRITERION_2,
        "the subtask should point at its parent task",
    )
    expect(
        subtask["milestone_id"] == team.milestone_id,
        CRITERION_2,
        "a subtask inherits its parent's milestone when it is created without one",
    )

    # The task depends on its prerequisite, and the prerequisite lists its dependent.
    linked = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/dependencies",
        json={"depends_on_task_id": prerequisite["id"]},
        actor=team.member,
        criterion=CRITERION_2,
        status=201,
    )
    expect(
        [item["id"] for item in linked.json()["prerequisites"]] == [prerequisite["id"]],
        CRITERION_2,
        "the task should list the prerequisite it depends on",
    )
    upstream = await api(
        client,
        "GET",
        f"/api/tasks/{prerequisite['id']}",
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    expect(
        [item["id"] for item in upstream.json()["dependents"]] == [task["id"]],
        CRITERION_2,
        "the prerequisite should list the task that depends on it",
    )

    # An attachment is uploaded and listed on the task.
    payload = b"column layout: todo | in progress | under review | completed"
    uploaded = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("board-wireframe.txt", payload, "text/plain")},
        actor=team.member,
        criterion=CRITERION_2,
        status=201,
    )
    attachment = uploaded.json()
    expect(
        attachment["filename"] == "board-wireframe.txt",
        CRITERION_2,
        "the attachment keeps its filename",
    )
    expect(
        attachment["size_bytes"] == len(payload),
        CRITERION_2,
        "the attachment records its size in bytes",
    )

    # The task detail carries the whole breakdown.
    detail = await api(
        client,
        "GET",
        f"/api/tasks/{task['id']}",
        actor=team.owner,
        criterion=CRITERION_2,
        status=200,
    )
    body = detail.json()
    expect(
        [item["id"] for item in body["subtasks"]] == [subtask["id"]],
        CRITERION_2,
        "the parent task should embed its subtask",
    )
    expect(
        [item["id"] for item in body["attachments"]] == [attachment["id"]],
        CRITERION_2,
        "the task detail should list the uploaded attachment",
    )
    expect(body["logged_hours"] == 0.0, CRITERION_2, "no time has been logged yet")

    # Both assignees are told about the work they were given.
    for actor in (team.member, team.manager):
        feed = await notifications(client, actor, CRITERION_2)
        assigned = types_for(feed, task["id"])
        expect(
            assigned.count("task_assigned") == 1,
            CRITERION_2,
            f"{actor.display_name} should be notified once about the task they were assigned to",
        )

    grace_feed = await notifications(client, team.manager, CRITERION_2)
    expect(
        types_for(grace_feed, subtask["id"]).count("task_assigned") == 1,
        CRITERION_2,
        "the assignee of a subtask is notified about it as well",
    )


async def test_the_task_moves_through_every_workflow_stage(client, team):
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_2,
        title="Design the board API",
        priority="high",
        estimate_hours=6,
        due_date=iso(timedelta(days=5)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id, team.manager.id],
    )

    # To Do -> In Progress.
    in_progress = await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "in_progress", "note": "starting on the schema"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    expect(
        in_progress.json()["status"] == "in_progress",
        CRITERION_2,
        "the task should move to In Progress",
    )
    expect(
        in_progress.json()["completed_at"] is None,
        CRITERION_2,
        "a task in progress is not completed",
    )

    # In Progress -> Under Review.
    under_review = await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "under_review"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    expect(
        under_review.json()["status"] == "under_review",
        CRITERION_2,
        "the task should move to Under Review",
    )

    # The other assignee and the workspace owner are asked to review it.
    for actor in (team.manager, team.owner):
        feed = await notifications(client, actor, CRITERION_2)
        expect(
            types_for(feed, task["id"]).count("review_requested") == 1,
            CRITERION_2,
            f"{actor.display_name} should be asked to review the task",
        )

    # The person who moved the task is not notified about their own move.
    mover_feed = await notifications(client, team.member, CRITERION_2)
    expect(
        "review_requested" not in types_for(mover_feed, task["id"]),
        CRITERION_2,
        "the member who moved the task should not be notified about their own move",
    )

    # Under Review -> Completed.
    completed = await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "completed"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    body = completed.json()
    expect(body["status"] == "completed", CRITERION_2, "the task should move to Completed")
    expect(
        body["completed_at"] is not None and body["completed_at"].endswith("Z"),
        CRITERION_2,
        "completing a task records when it was completed",
    )
    expect(
        body["completed_by"] == team.member.id,
        CRITERION_2,
        "completing a task records who completed it",
    )


async def test_board_list_and_timeline_views_reflect_the_move(client, team):
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_2,
        title="Design the board API",
        priority="high",
        estimate_hours=6,
        due_date=iso(timedelta(days=5)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id, team.manager.id],
    )
    await create_task(
        client,
        team.project_id,
        team.member,
        CRITERION_2,
        title="Write the OpenAPI schema",
        parent_task_id=task["id"],
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/attachments",
        files={"file": ("board-wireframe.txt", b"column layout", "text/plain")},
        actor=team.member,
        criterion=CRITERION_2,
        status=201,
    )
    await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "completed"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )

    # The board shows the card in the Completed column, with its subtask and attachment.
    board = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/board",
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    columns = board.json()["columns"]
    expect(
        [column["status"] for column in columns]
        == ["todo", "in_progress", "under_review", "completed"],
        CRITERION_2,
        "the board always shows the four workflow columns in order",
    )
    by_status = {column["status"]: column for column in columns}
    expect(
        by_status["completed"]["count"] == 1,
        CRITERION_2,
        "the completed task should appear in the Completed column",
    )
    expect(
        by_status["todo"]["count"] == 0,
        CRITERION_2,
        "the To Do column should be empty once the task has moved on",
    )
    card = by_status["completed"]["tasks"][0]
    expect(card["id"] == task["id"], CRITERION_2, "the card in Completed is the moved task")
    expect(card["status"] == "completed", CRITERION_2, "the card carries the new status")
    expect(card["subtask_count"] == 1, CRITERION_2, "the card counts its subtasks")
    expect(card["attachment_count"] == 1, CRITERION_2, "the card counts its attachments")
    expect(
        card["start_date"].endswith("T00:00:00Z"),
        CRITERION_2,
        "every card carries a start date so the timeline can place it on a bar",
    )

    # The list view shows the same card with the new status.
    listed = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/tasks",
        params={"view": "list"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    items = listed.json()["items"]
    expect(
        [item["id"] for item in items] == [task["id"]],
        CRITERION_2,
        "the list view shows the top-level task and keeps its subtask inside the card",
    )
    expect(
        items[0]["status"] == "completed",
        CRITERION_2,
        "the list view reflects the status change",
    )

    # The timeline view returns the same cards.
    timeline = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/tasks",
        params={"view": "timeline"},
        actor=team.member,
        criterion=CRITERION_2,
        status=200,
    )
    expect(
        timeline.json()["items"] == items,
        CRITERION_2,
        "the timeline view returns the same cards as the list view",
    )
