from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import Milestone, Project, Task, TaskAttachment, TaskStatus, User, Workspace
from ..models.base import iso_utc, utcnow
from .attachments import delete_attachment_files
from .workspaces import validate_name


def _field_error(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "validation_error",
        "Request validation failed",
        [{"field": field, "message": message}],
    )


def serialize_milestone(session: Session, milestone: Milestone) -> dict:
    task_count = (
        session.scalar(
            select(func.count()).select_from(Task).where(Task.milestone_id == milestone.id)
        )
        or 0
    )
    return {
        "id": str(milestone.id),
        "title": milestone.title,
        "target_date": iso_utc(milestone.target_date),
        "task_count": task_count,
    }


def serialize_project(session: Session, project: Project, *, include_milestones: bool) -> dict:
    task_count = (
        session.scalar(
            select(func.count()).select_from(Task).where(Task.project_id == project.id)
        )
        or 0
    )
    completed_count = (
        session.scalar(
            select(func.count())
            .select_from(Task)
            .where(Task.project_id == project.id, Task.status == TaskStatus.COMPLETED)
        )
        or 0
    )
    payload = {
        "id": str(project.id),
        "workspace_id": str(project.workspace_id),
        "name": project.name,
        "description": project.description,
        "target_deadline": iso_utc(project.target_deadline),
        "task_count": task_count,
        "completed_task_count": completed_count,
        "created_at": iso_utc(project.created_at),
    }
    if include_milestones:
        milestones = list(
            session.scalars(
                select(Milestone)
                .where(Milestone.project_id == project.id)
                .order_by(Milestone.target_date.asc(), Milestone.created_at.asc())
            ).all()
        )
        payload["milestones"] = [serialize_milestone(session, item) for item in milestones]
    return payload


def create_project(
    session: Session,
    workspace: Workspace,
    actor: User,
    *,
    name: str,
    description: str | None,
    target_deadline: datetime | None,
) -> Project:
    now = utcnow()
    project = Project(
        workspace_id=workspace.id,
        name=validate_name(name),
        description=description,
        target_deadline=target_deadline,
        created_by=actor.id,
        created_at=now,
        updated_at=now,
    )
    session.add(project)
    session.commit()
    return project


def update_project(session: Session, project: Project, data: dict) -> Project:
    if "name" in data and data["name"] is not None:
        project.name = validate_name(data["name"])
    if "description" in data:
        project.description = data["description"]
    if "target_deadline" in data:
        project.target_deadline = data["target_deadline"]
    project.updated_at = utcnow()
    session.commit()
    return project


def delete_project(session: Session, project: Project, settings) -> None:
    task_ids = select(Task.id).where(Task.project_id == project.id)
    storage_keys = list(
        session.scalars(
            select(TaskAttachment.storage_key).where(TaskAttachment.task_id.in_(task_ids))
        ).all()
    )
    session.delete(project)
    session.commit()
    delete_attachment_files(settings, storage_keys)


def create_milestone(
    session: Session, project: Project, *, title: str, target_date: datetime
) -> Milestone:
    now = utcnow()
    milestone = Milestone(
        project_id=project.id,
        title=validate_name(title, "title"),
        target_date=target_date,
        created_at=now,
        updated_at=now,
    )
    session.add(milestone)
    session.commit()
    return milestone


def update_milestone(session: Session, milestone: Milestone, data: dict) -> Milestone:
    if "title" in data and data["title"] is not None:
        milestone.title = validate_name(data["title"], "title")
    if "target_date" in data and data["target_date"] is not None:
        milestone.target_date = data["target_date"]
    milestone.updated_at = utcnow()
    session.commit()
    return milestone


def delete_milestone(session: Session, milestone: Milestone) -> None:
    session.delete(milestone)
    session.commit()
