from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..jobs.deadline_alerts import run_deadline_alerts
from ..models import GlobalRole, User
from ..schemas.jobs import AlertRunResultOut, DeadlineAlertRunRequest
from ..security import get_current_user
from ..services.rbac import require_global_role

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("/deadline-alerts", response_model=AlertRunResultOut)
def run_deadline_alert_job(
    request: Request,
    payload: DeadlineAlertRunRequest | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    require_global_role(user, GlobalRole.ADMIN)
    now = payload.now if payload is not None else None
    result = run_deadline_alerts(session, now=now, settings=request.app.state.settings)
    return result.as_dict()
