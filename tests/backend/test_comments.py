from __future__ import annotations


async def test_create_comment_trims_the_body(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "  Looks good to me  "},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["body"] == "Looks good to me"
    assert body["is_blocker"] is False
    assert body["author"]["id"] == owner.id
    assert body["mentions"] == []
    assert body["created_at"].endswith("Z")


async def test_comment_body_is_validated(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    empty = await client.post(
        f"/api/tasks/{task['id']}/comments", json={"body": "   "}, headers=owner.headers
    )
    assert empty.status_code == 400
    assert empty.json()["error"]["fields"][0]["field"] == "body"

    too_long = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "x" * 5001},
        headers=owner.headers,
    )
    assert too_long.status_code == 400
    assert too_long.json()["error"]["fields"][0]["message"] == "must be at most 5000 characters"


async def test_mentions_resolve_by_email_local_part_and_display_name(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    by_handle = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Ping @member about this"},
        headers=owner.headers,
    )
    assert [item["id"] for item in by_handle.json()["mentions"]] == [member.id]

    by_name = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Ping @MiaMember about this"},
        headers=owner.headers,
    )
    assert [item["id"] for item in by_name.json()["mentions"]] == [member.id]

    feed = await client.get("/api/notifications", headers=member.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert types.count("mention") == 2


async def test_mentions_ignore_unknown_handles_and_the_author(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    await make_user("outsider@example.com", "Otto Outsider")
    task = await make_task(project_id, owner)

    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@outsider @nobody @owner hello"},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["mentions"] == []

    feed = await client.get("/api/notifications", headers=owner.headers)
    assert feed.json()["total"] == 0


async def test_a_handle_matching_two_members_notifies_both(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    workspace_id = workspace_with_project["workspace_id"]
    project_id = workspace_with_project["project_id"]

    # Both members match @gracehopper: the first through the local part of the email
    # address, the second through the display name with its whitespace removed.
    by_email = await make_user("gracehopper@example.com", "Grace Hopper")
    by_name = await make_user("g.hopper@example.com", "GraceHopper")
    for newcomer in (by_email, by_name):
        invited = await client.post(
            f"/api/workspaces/{workspace_id}/members",
            json={"email": newcomer.email, "role": "member"},
            headers=owner.headers,
        )
        assert invited.status_code == 201, invited.text

    task = await make_task(project_id, owner, title="Ambiguous handle")
    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@gracehopper please look"},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert {item["id"] for item in response.json()["mentions"]} == {by_email.id, by_name.id}

    for member in (by_email, by_name):
        feed = await client.get("/api/notifications", headers=member.headers)
        types = [item["type"] for item in feed.json()["items"]]
        assert types.count("mention") == 1

    author_feed = await client.get("/api/notifications", headers=owner.headers)
    assert author_feed.json()["total"] == 0


async def test_a_member_is_notified_once_per_comment(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Repeated mentions")

    response = await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "@member @member @MiaMember ping"},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert [item["id"] for item in response.json()["mentions"]] == [member.id]

    feed = await client.get("/api/notifications", headers=member.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert types.count("mention") == 1


async def test_blocker_flag_is_reflected_on_the_task(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    assert task["has_blocker"] is False

    await client.post(
        f"/api/tasks/{task['id']}/comments",
        json={"body": "Waiting on the API keys", "is_blocker": True},
        headers=owner.headers,
    )
    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert detail.json()["has_blocker"] is True
    assert detail.json()["comment_count"] == 1

    board = await client.get(f"/api/projects/{project_id}/board", headers=owner.headers)
    card = board.json()["columns"][0]["tasks"][0]
    assert card["has_blocker"] is True
    assert card["comment_count"] == 1


async def test_comments_are_listed_oldest_first_with_pagination(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    for index in range(3):
        await client.post(
            f"/api/tasks/{task['id']}/comments",
            json={"body": f"Comment {index}"},
            headers=owner.headers,
        )
    response = await client.get(
        f"/api/tasks/{task['id']}/comments",
        params={"limit": 2, "offset": 0},
        headers=owner.headers,
    )
    body = response.json()
    assert body["total"] == 3
    assert body["limit"] == 2
    assert [item["body"] for item in body["items"]] == ["Comment 0", "Comment 1"]


async def test_a_non_member_cannot_comment_or_approve(
    client, workspace_with_project, make_task, make_user
):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    outsider = await make_user("outsider@example.com", "Otto Outsider")
    task = await make_task(project_id, owner, title="Members only")
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=owner.headers
    )

    comment = await client.post(
        f"/api/tasks/{task['id']}/comments", json={"body": "Let me in"}, headers=outsider.headers
    )
    assert comment.status_code == 403
    assert comment.json()["error"]["code"] == "forbidden"

    # The task is in under_review, so the 403 comes from the permission check and not
    # from the 409 that a non-reviewable task would produce.
    approve = await client.post(f"/api/tasks/{task['id']}/approve", headers=outsider.headers)
    assert approve.status_code == 403
    assert approve.json()["error"]["code"] == "forbidden"

    detail = await client.get(f"/api/tasks/{task['id']}", headers=owner.headers)
    assert detail.json()["status"] == "under_review"
    assert detail.json()["comment_count"] == 0


async def test_approval_requires_under_review(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)
    response = await client.post(f"/api/tasks/{task['id']}/approve", headers=owner.headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_approval_completes_the_task_and_notifies_the_team(
    client, workspace_with_project, make_task
):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner, title="Ready for review", assignee_ids=[member.id])
    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=owner.headers
    )

    approved = await client.post(
        f"/api/tasks/{task['id']}/approve", json={"note": "Nice work"}, headers=owner.headers
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "completed"
    assert body["completed_at"].endswith("Z")
    assert body["completed_by"] == owner.id

    feed = await client.get("/api/notifications", headers=member.headers)
    types = [item["type"] for item in feed.json()["items"]]
    assert "approval_recorded" in types

    again = await client.post(f"/api/tasks/{task['id']}/approve", headers=owner.headers)
    assert again.status_code == 409


async def test_a_member_may_comment_and_approve(client, workspace_with_project, make_task):
    owner = workspace_with_project["owner"]
    member = workspace_with_project["member"]
    project_id = workspace_with_project["project_id"]
    task = await make_task(project_id, owner)

    comment = await client.post(
        f"/api/tasks/{task['id']}/comments", json={"body": "On it"}, headers=member.headers
    )
    assert comment.status_code == 201

    await client.patch(
        f"/api/tasks/{task['id']}/status", json={"status": "under_review"}, headers=member.headers
    )
    approved = await client.post(f"/api/tasks/{task['id']}/approve", headers=member.headers)
    assert approved.status_code == 200
