"""Scenario 3 — real-time collaboration.

Comment with an ``@mention``, flag a blocker, record a quick approval and assert the
notifications the team receives.
"""

from __future__ import annotations

from datetime import timedelta

from support import CRITERION_3, api, create_task, expect, iso, notifications, types_for


async def test_a_mention_and_a_blocker_reach_the_team(client, team):
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_3,
        title="Ship the billing report",
        estimate_hours=8,
        due_date=iso(timedelta(days=4)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id],
    )

    # A comment that mentions a teammate by their handle.
    mention = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@grace can you check the staging credentials?"},
        actor=team.member,
        criterion=CRITERION_3,
        status=201,
    )
    expect(
        [item["id"] for item in mention.json()["mentions"]] == [team.manager.id],
        CRITERION_3,
        "the mention should resolve to the teammate whose handle was written",
    )
    expect(
        mention.json()["author"]["id"] == team.member.id,
        CRITERION_3,
        "the comment records its author",
    )

    grace_feed = await notifications(client, team.manager, CRITERION_3)
    expect(
        types_for(grace_feed, task["id"]).count("mention") == 1,
        CRITERION_3,
        "the mentioned teammate should be notified once",
    )
    author_feed = await notifications(client, team.member, CRITERION_3)
    expect(
        "mention" not in types_for(author_feed, task["id"]),
        CRITERION_3,
        "the author of a comment is never notified about their own mention",
    )

    # A blocker is flagged on the task and shows up on the board card.
    blocker = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Blocked on the staging credentials", "is_blocker": True},
        actor=team.member,
        criterion=CRITERION_3,
        status=201,
    )
    expect(blocker.json()["is_blocker"] is True, CRITERION_3, "the comment is flagged as a blocker")

    detail = await api(
        client,
        "GET",
        f"/api/tasks/{task['id']}",
        actor=team.owner,
        criterion=CRITERION_3,
        status=200,
    )
    expect(detail.json()["has_blocker"] is True, CRITERION_3, "the task reports that it is blocked")
    expect(detail.json()["comment_count"] == 2, CRITERION_3, "the task counts both comments")

    board = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/board",
        actor=team.owner,
        criterion=CRITERION_3,
        status=200,
    )
    card = board.json()["columns"][0]["tasks"][0]
    expect(card["id"] == task["id"], CRITERION_3, "the task is still in the To Do column")
    expect(card["has_blocker"] is True, CRITERION_3, "the board card shows the blocker indicator")

    # The thread is readable oldest first by every member of the workspace.
    thread = await api(
        client,
        "GET",
        f"/api/tasks/{task['id']}/comments",
        actor=team.manager,
        criterion=CRITERION_3,
        status=200,
    )
    expect(thread.json()["total"] == 2, CRITERION_3, "the thread lists both comments")
    expect(
        [item["body"] for item in thread.json()["items"]]
        == ["@grace can you check the staging credentials?", "Blocked on the staging credentials"],
        CRITERION_3,
        "the comment thread is ordered oldest first",
    )


async def test_a_quick_approval_completes_the_task_and_notifies_the_team(client, team):
    task = await create_task(
        client,
        team.project_id,
        team.owner,
        CRITERION_3,
        title="Ship the billing report",
        estimate_hours=8,
        due_date=iso(timedelta(days=4)),
        milestone_id=team.milestone_id,
        assignee_ids=[team.member.id],
    )
    await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Blocked on the staging credentials", "is_blocker": True},
        actor=team.member,
        criterion=CRITERION_3,
        status=201,
    )

    # The assignee hands the task over for review.
    await api(
        client,
        "PATCH",
        f"/api/tasks/{task['id']}/status",
        json={"status": "under_review"},
        actor=team.member,
        criterion=CRITERION_3,
        status=200,
    )

    # A reviewer records a quick approval, which completes the task.
    approved = await api(
        client,
        "POST",
        f"/api/tasks/{task['id']}/approve",
        json={"note": "Nice work"},
        actor=team.manager,
        criterion=CRITERION_3,
        status=200,
    )
    body = approved.json()
    expect(body["status"] == "completed", CRITERION_3, "an approval completes the task")
    expect(
        body["completed_at"] is not None and body["completed_at"].endswith("Z"),
        CRITERION_3,
        "an approval records when the task was completed",
    )
    expect(
        body["completed_by"] == team.manager.id,
        CRITERION_3,
        "an approval records the reviewer who completed the task",
    )

    # The assignee and the creator are told about the approval; the reviewer is not.
    for actor in (team.member, team.owner):
        feed = await notifications(client, actor, CRITERION_3)
        expect(
            types_for(feed, task["id"]).count("approval_recorded") == 1,
            CRITERION_3,
            f"{actor.display_name} should be notified that the task was approved",
        )
    reviewer_feed = await notifications(client, team.manager, CRITERION_3)
    expect(
        "approval_recorded" not in types_for(reviewer_feed, task["id"]),
        CRITERION_3,
        "the reviewer is not notified about their own approval",
    )

    # A blocker on a completed task is resolved and leaves the status report.
    report = await api(
        client,
        "GET",
        f"/api/projects/{team.project_id}/reports/status",
        actor=team.owner,
        criterion=CRITERION_3,
        status=200,
    )
    expect(
        report.json()["summary"]["blocker_count"] == 0,
        CRITERION_3,
        "a blocker is resolved once its task is completed",
    )
    expect(
        report.json()["summary"]["completed_count"] == 1,
        CRITERION_3,
        "the approved task appears in the completed section of the status report",
    )
