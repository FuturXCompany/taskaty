from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import User, WorkspaceRole
from ..models.base import as_utc, utcnow
from ..schemas.analytics import (
    MilestoneReportOut,
    StatusReportOut,
    VelocityReportOut,
    WorkloadReportOut,
)
from ..security import get_current_user
from ..services import analytics as analytics_service
from ..services import reports as report_service
from ..services.rbac import parse_uuid, resolve_project

router = APIRouter(prefix="/api/projects", tags=["analytics"])

DEFAULT_BUCKETS = {"day": 14, "week": 12, "month": 12}


def _field_error(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": field, "message": message}],
    )


def _parse_datetime(value: str | None, field: str) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        if len(text) == 10:
            parsed_date = date.fromisoformat(text)
            return datetime(
                parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=timezone.utc
            )
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise _field_error(field, "must be an ISO-8601 date") from None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@router.get("/{project_id}/analytics/workload", response_model=WorkloadReportOut)
def workload(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    return analytics_service.build_workload(session, project, request.app.state.settings)


@router.get("/{project_id}/analytics/velocity", response_model=VelocityReportOut)
def velocity(
    project_id: str,
    period: str = "week",
    buckets: int | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    if period not in DEFAULT_BUCKETS:
        raise _field_error("period", "must be one of: day, week, month")
    count = DEFAULT_BUCKETS[period] if buckets is None else buckets
    if count < 1 or count > 52:
        raise _field_error("buckets", "must be between 1 and 52")
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    return analytics_service.build_velocity(
        session, project, period=period, bucket_count=count
    )


@router.get("/{project_id}/analytics/milestones", response_model=MilestoneReportOut)
def milestone_progress(
    project_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )
    return analytics_service.build_milestone_report(session, project)


@router.get(
    "/{project_id}/reports/status",
    response_model=None,
    responses={200: {"model": StatusReportOut}},
)
def status_report(
    project_id: str,
    format: str = "json",
    since: str | None = None,
    until: str | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
):
    if format not in {"json", "csv"}:
        raise _field_error("format", "must be one of: json, csv")
    project, _workspace, _role = resolve_project(
        session, parse_uuid(project_id, "Project"), user, WorkspaceRole.MANAGER
    )

    now = utcnow()
    until_value = _parse_datetime(until, "until") or now
    since_value = _parse_datetime(since, "since") or (until_value - timedelta(days=7))

    bundle = report_service.build_status_report(
        session, project, since=since_value, until=until_value, now=now
    )
    if format == "csv":
        payload = report_service.render_status_report_csv(bundle.csv_rows)
        generated = as_utc(now)
        filename = (
            f"taskaty-status-{report_service.project_slug(project.name)}-"
            f"{generated.date().isoformat()}.csv"
        )
        return Response(
            content=payload,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return bundle.report
