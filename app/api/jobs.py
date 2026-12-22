"""Job endpoints."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from ..db import as_utc, get_db
from ..jobs.deadline_alerts import AlertRunResult, run_deadline_alerts
from ..models import GlobalRole, User
from ..security import require_global_role

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class DeadlineAlertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    now: datetime | None = None


@router.post("/deadline-alerts", response_model=AlertRunResult)
def run_deadline_alert_job(
    request: Request,
    payload: DeadlineAlertRequest | None = Body(default=None),
    _admin: User = Depends(require_global_role(GlobalRole.ADMIN.value)),
    session: Session = Depends(get_db),
) -> AlertRunResult:
    now = as_utc(payload.now) if payload is not None and payload.now is not None else None
    return run_deadline_alerts(
        session,
        now=now,
        reminder_window_hours=request.app.state.settings.reminder_window_hours,
    )
