from __future__ import annotations

from .common import ApiModel, ResponseModel, UtcDatetime


class DeadlineAlertRunRequest(ApiModel):
    now: UtcDatetime | None = None


class AlertRunResultOut(ResponseModel):
    reminders_created: int
    overdue_flagged: int
    overdue_notifications_created: int
    skipped_duplicates: int
    ran_at: str
