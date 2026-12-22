"""Analytics and status-report endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas.analytics import MilestoneReport, StatusReport, VelocityReport, WorkloadReport
from ..security import get_current_user
from ..services import analytics as analytics_service
from ..services import reports as report_service
from ..services.rbac import require_project_role

router = APIRouter(tags=["analytics"])


@router.get("/api/projects/{project_id}/analytics/workload", response_model=WorkloadReport)
def workload(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WorkloadReport:
    project, _role = require_project_role(session, user, project_id, "manager")
    return analytics_service.workload_report(session, project, _role and None or None) if False else (
        analytics_service.workload_report(session, project, _settings(session))
    )


@router.get("/api/projects/{project_id}/analytics/velocity", response_model=VelocityReport)
def velocity(
    project_id: uuid.UUID,
    period: Literal["day", "week", "month"] = "week",
    buckets: int | None = Query(default=None, ge=1, le=52),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> VelocityReport:
    project, _role = require_project_role(session, user, project_id, "manager")
    default_buckets = {"day": 14, "week": 12, "month": 12}[period]
    return analytics_service.velocity_report(session, project, period, buckets or default_buckets)


@router.get("/api/projects/{project_id}/analytics/milestones", response_model=MilestoneReport)
def milestones(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> MilestoneReport:
    project, _role = require_project_role(session, user, project_id, "manager")
    return analytics_service.milestone_report(session, project)


@router.get("/api/projects/{project_id}/reports/status")
def status_report(
    project_id: uuid.UUID,
    format: Literal["json", "csv"] = "json",
    since: datetime | None = None,
    until: datetime | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _role = require_project_role(session, user, project_id, "manager")
    data = report_service.build_report_data(session, project, since=since, until=until)
    if format == "csv":
        return Response(
            content=report_service.to_csv(data),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{report_service.csv_filename(data)}"'},
        )
    return report_service.to_status_report(data)
