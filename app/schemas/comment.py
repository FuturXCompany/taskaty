from __future__ import annotations

from .common import ApiModel, ResponseModel
from .task import AssigneeOut


class CommentCreateRequest(ApiModel):
    body: str
    is_blocker: bool = False


class ApprovalRequest(ApiModel):
    note: str | None = None


class CommentOut(ResponseModel):
    id: str
    task_id: str
    author: AssigneeOut
    body: str
    is_blocker: bool
    mentions: list[AssigneeOut]
    created_at: str
