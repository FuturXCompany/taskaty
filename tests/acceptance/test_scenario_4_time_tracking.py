"""Scenario 4 — time tracking and deadline alerts.

Log hours, use the start/stop timer, assert the total logged hours and the overdue flag
on a past-due task, then run the deadline-alert sweep and assert the reminder and
overdue notifications, including idempotency on a second run.
"""

from __future__ import annotations

from datetime import timedelta

from support import CRITERION_4, api, create_task, expect, iso, notifications, types_for


async def test_hours_and_the_timer_are_recorded_on_the_task(client, team):
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_4,
        title="Ship the billing report",
        estimate_hours=8,
        due_date=iso(timedelta(days=3)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id],
    )

    # A manual entry.
    manual = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/time-entries",
        json={"hours": 2.5, "note": "Paired on the report layout"},
        actor=team.member,
        criterion=CRITERION_4,
        status=201,
    )
    expect(manual.json()["hours"] == 2.5, CRITERION_4, "the manual entry keeps its hours")
    expect(manual.json()["source"] == "manual", CRITERION_4, "a manual entry is marked as manual")
    expect(
        manual.json()["user"]["id"] == team.member.id,
        CRITERION_4,
        "the entry records who logged the time",
    )

    # The start/stop timer.
    started = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/timer/start",
        actor=team.member,
        criterion=CRITERION_4,
        status=201,
    )
    expect(started.json()["stopped_at"] is None, CRITERION_4, "a started timer is running")
    expect(
        started.json()["stopped_previous"] is False,
        CRITERION_4,
        "the first timer of the day stops nothing",
    )

    active = await api(
        client, "GET", "/api/timers/active", actor=team.member, criterion=CRITERION_4, status=200
    )
    expect(
        active.json()["timer"]["id"] == started.json()["id"],
        CRITERION_4,
        "the running timer is the active timer of its owner",
    )

    stopped = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/timer/stop",
        actor=team.member,
        criterion=CRITERION_4,
        status=200,
    )
    timer_entry = stopped.json()["time_entry"]
    expect(
        stopped.json()["timer"]["stopped_at"].endswith("Z"),
        CRITERION_4,
        "stopping a timer records when it stopped",
    )
    expect(
        timer_entry["source"] == "timer",
        CRITERION_4,
        "stopping a timer writes a time entry marked as a timer entry",
    )
    expect(timer_entry["hours"] >= 0.01, CRITERION_4, "a stopped timer logs at least 0.01 hours")

    idle = await api(
        client, "GET", "/api/timers/active", actor=team.member, criterion=CRITERION_4, status=200
    )
    expect(idle.json()["timer"] is None, CRITERION_4, "no timer is running after it was stopped")

    # The task reports the total of every entry, manual and timer alike.
    expected_total = round(2.5 + timer_entry["hours"], 2)
    entries = await api(
        client,
        "GET",
        f"/api/tasks/{task['id']}/time-entries",
        actor=team.member,
        criterion=CRITERION_4,
        status=200,
    )
    expect(entries.json()["total"] == 2, CRITERION_4, "the task has two time entries")
    expect(
        entries.json()["total_hours"] == expected_total,
        CRITERION_4,
        f"the task should report {expected_total} logged hours, got {entries.json()['total_hours']}",
    )

    detail = await api(
        client,
        "GET",
        f"/api/tasks/{task['id']}",
        actor=team.owner,
        criterion=CRITERION_4,
        status=200,
    )
    expect(
        detail.json()["logged_hours"] == expected_total,
        CRITERION_4,
        "the task detail reports the same total logged hours",
    )


async def test_the_alert_sweep_reminds_notifies_and_is_idempotent(client, team):
    due_soon = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_4,
        title="Ship the billing report",
        estimate_hours=8,
        due_date=iso(timedelta(hours=6)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id, team.manager.id],
    )
    past_due = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_4,
        title="Fix the login redirect",
        due_date=iso(timedelta(days=-2)),
        assignee_ids=[team.member.id],
    )
    about_to_be_late = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_4,
        title="Patch the export endpoint",
        due_date=iso(timedelta(hours=1)),
        assignee_ids=[team.member.id],
    )

    # A task whose due date has already passed is flagged as overdue straight away.
    expect(
        past_due["is_overdue"] is True,
        CRITERION_4,
        "a task created with a past due date is overdue",
    )
    expect(
        about_to_be_late["is_overdue"] is False,
        CRITERION_4,
        "a task that is not due yet is not overdue",
    )

    # The sweep runs two hours from now: the first task is due within the reminder
    # window, the third one has just gone past its due date.
    run_at = iso(timedelta(hours=2))
    first = await api(
        client,
        "POST",
        "/api/jobs/deadline-alerts",
        json={"now": run_at},
        actor=team.admin,
        criterion=CRITERION_4,
        status=200,
    )
    result = first.json()
    expect(
        result["reminders_created"] == 2,
        CRITERION_4,
        "both assignees of the task due within the window should get a reminder",
    )
    expect(
        result["overdue_flagged"] == 1,
        CRITERION_4,
        "the task that just went past its due date should be flagged as overdue",
    )
    expect(
        result["overdue_notifications_created"] == 4,
        CRITERION_4,
        "each of the two overdue tasks should notify the workspace owner and manager",
    )
    expect(
        result["skipped_duplicates"] == 0,
        CRITERION_4,
        "the first run of the day skips nothing",
    )
    expect(result["ran_at"].endswith("Z"), CRITERION_4, "the run reports when it ran")

    # The reminder reaches every assignee of the task that is due soon.
    for actor in (team.member, team.manager):
        feed = await notifications(client, actor, CRITERION_4)
        expect(
            types_for(feed, due_soon["id"]).count("deadline_reminder") == 1,
            CRITERION_4,
            f"{actor.display_name} should get one deadline reminder for the task due soon",
        )

    # The overdue alerts reach the workspace owner and manager, once per task.
    for actor in (team.owner, team.manager):
        feed = await notifications(client, actor, CRITERION_4)
        expect(
            types_for(feed, past_due["id"]).count("overdue") == 1,
            CRITERION_4,
            f"{actor.display_name} should be notified that the past-due task is overdue",
        )
        expect(
            types_for(feed, about_to_be_late["id"]).count("overdue") == 1,
            CRITERION_4,
            f"{actor.display_name} should be notified that the newly late task is overdue",
        )

    # The flag is visible on the task itself.
    detail = await api(
        client,
        "GET",
        f"/api/tasks/{about_to_be_late['id']}",
        actor=team.member,
        criterion=CRITERION_4,
        status=200,
    )
    expect(
        detail.json()["is_overdue"] is True,
        CRITERION_4,
        "the sweep flags the task that went past its due date",
    )

    # A second run on the same day creates nothing new.
    second = await api(
        client,
        "POST",
        "/api/jobs/deadline-alerts",
        json={"now": run_at},
        actor=team.admin,
        criterion=CRITERION_4,
        status=200,
    )
    again = second.json()
    expect(again["reminders_created"] == 0, CRITERION_4, "a second run creates no new reminder")
    expect(again["overdue_flagged"] == 0, CRITERION_4, "a second run flags no task twice")
    expect(
        again["overdue_notifications_created"] == 0,
        CRITERION_4,
        "a second run creates no new overdue notification",
    )
    expect(
        again["skipped_duplicates"] == 6,
        CRITERION_4,
        "a second run skips the two reminders and the four overdue notifications it already sent",
    )

    member_feed = await notifications(client, team.member, CRITERION_4)
    expect(
        types_for(member_feed, due_soon["id"]).count("deadline_reminder") == 1,
        CRITERION_4,
        "the assignee still has exactly one reminder after the second run",
    )
    owner_feed = await notifications(client, team.owner, CRITERION_4)
    expect(
        types_for(owner_feed).count("overdue") == 2,
        CRITERION_4,
        "the workspace owner still has exactly one overdue notification per overdue task",
    )
