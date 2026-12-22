"""Issue #7 - comments, mentions, blockers and quick approvals."""

from __future__ import annotations


async def _task(client, fixture, **overrides):
    payload = {"title": "Design the board API"}
    payload.update(overrides)
    response = await client.post(
        f"/api/projects/{fixture.project['id']}/tasks", json=payload, headers=fixture.owner["headers"]
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_comment_thread_is_oldest_first(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    for body in ("First comment", "Second comment"):
        response = await client.post(
            f"/api/tasks/{task['id']}/comments", json={"body": body}, headers=fixture.ada["headers"]
        )
        assert response.status_code == 201, response.text

    listing = await client.get(f"/api/tasks/{task['id']}/comments", headers=fixture.ada["headers"])
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert [item["body"] for item in body["items"]] == ["First comment", "Second comment"]
    assert body["items"][0]["author"]["display_name"] == "Ada Lovelace"
    assert body["items"][0]["created_at"].endswith("Z")


async def test_empty_comment_body_returns_400(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    for body in ("", "   "):
        response = await client.post(
            f"/api/tasks/{task['id']}/comments", json={"body": body}, headers=fixture.ada["headers"]
        )
        assert response.status_code == 400
        assert response.json()["error"]["fields"][0]["field"] == "body"


async def test_mentions_create_notifications_and_ignore_unknown_handles(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Blocked on the staging credentials @grace and @nobody"},
        headers=fixture.ada["headers"],
    )
    assert response.status_code == 201, response.text
    comment = response.json()
    assert [mention["display_name"] for mention in comment["mentions"]] == ["Grace Hopper"]

    grace_notifications = (await client.get("/api/notifications", headers=fixture.grace["headers"])).json()
    assert grace_notifications["total"] == 1
    assert grace_notifications["items"][0]["type"] == "mention"

    ada_notifications = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()
    assert ada_notifications["total"] == 0


async def test_mention_matching_is_case_insensitive_and_uses_display_name(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Ping @GraceHopper and @ADA"},
        headers=fixture.owner["headers"],
    )
    assert response.status_code == 201
    mentions = {mention["display_name"] for mention in response.json()["mentions"]}
    assert mentions == {"Grace Hopper", "Ada Lovelace"}


async def test_ambiguous_handle_notifies_every_matching_member(client, make_user, workspace_with_project):
    fixture = await workspace_with_project()
    twin = await make_user("grace.hopper@example.com", display_name="Grace Hopper")
    await client.post(
        f"/api/workspaces/{fixture.workspace['id']}/members",
        json={"email": twin["email"], "role": "member"},
        headers=fixture.owner["headers"],
    )
    task = await _task(client, fixture)
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@gracehopper please check"},
        headers=fixture.ada["headers"],
    )
    assert response.status_code == 201
    assert len(response.json()["mentions"]) == 2
    for member in (fixture.grace, twin):
        notifications = (await client.get("/api/notifications", headers=member["headers"])).json()
        assert notifications["total"] == 1


async def test_blocker_flag_is_reported_on_the_task(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Blocked on the staging credentials", "is_blocker": True},
        headers=fixture.ada["headers"],
    )
    assert response.status_code == 201
    assert response.json()["is_blocker"] is True

    detail = await client.get(f"/api/tasks/{task['id']}", headers=fixture.ada["headers"])
    assert detail.json()["has_blocker"] is True
    assert detail.json()["comment_count"] == 1

    board = await client.get(f"/api/projects/{fixture.project['id']}/board", headers=fixture.ada["headers"])
    card = board.json()["columns"][0]["tasks"][0]
    assert card["has_blocker"] is True


async def test_comment_body_is_stored_and_returned_as_plain_text(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    body = "<script>alert('xss')</script> plain text"
    response = await client.post(
        f"/api/tasks/{task['id']}/comments", json={"body": body}, headers=fixture.ada["headers"]
    )
    assert response.status_code == 201
    assert response.json()["body"] == body
    assert response.headers["content-type"].startswith("application/json")


async def test_approval_moves_under_review_to_completed(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture, assignee_ids=[fixture.ada["id"]])
    await client.patch(
        f"/api/tasks/{task['id']}/status",
        json={"status": "under_review"},
        headers=fixture.ada["headers"],
    )
    approved = await client.post(
        f"/api/tasks/{task['id']}/approve", json={"note": "Looks good"}, headers=fixture.owner["headers"]
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "completed"
    assert body["completed_at"] is not None
    assert body["completed_by"] == fixture.owner["id"]

    ada_notifications = (await client.get("/api/notifications", headers=fixture.ada["headers"])).json()
    assert any(item["type"] == "approval_recorded" for item in ada_notifications["items"])


async def test_approval_of_a_task_not_under_review_returns_409(client, workspace_with_project):
    fixture = await workspace_with_project()
    task = await _task(client, fixture)
    response = await client.post(f"/api/tasks/{task['id']}/approve", headers=fixture.owner["headers"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_non_members_cannot_comment_or_approve(client, workspace_with_project, make_user):
    fixture = await workspace_with_project()
    outsider = await make_user("outsider@example.com")
    task = await _task(client, fixture)
    comment = await client.post(
        f"/api/tasks/{task['id']}/comments", json={"body": "Hi"}, headers=outsider["headers"]
    )
    assert comment.status_code == 403
    approve = await client.post(f"/api/tasks/{task['id']}/approve", headers=outsider["headers"])
    assert approve.status_code == 403
    listing = await client.get(f"/api/tasks/{task['id']}/comments", headers=outsider["headers"])
    assert listing.status_code == 403
