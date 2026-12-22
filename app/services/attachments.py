from __future__ import annotations

import re
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import TaskAttachment
from ..models.base import iso_utc, utcnow


def serialize_attachment_summary(attachment: TaskAttachment) -> dict:
    return {
        "id": str(attachment.id),
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "created_at": iso_utc(attachment.created_at),
    }


def serialize_attachment(attachment: TaskAttachment) -> dict:
    payload = serialize_attachment_summary(attachment)
    payload["task_id"] = str(attachment.task_id)
    payload["uploaded_by"] = str(attachment.uploaded_by)
    return payload


def sanitize_filename(name: str | None) -> str:
    base = (name or "").replace("\\", "/").split("/")[-1].strip()
    base = re.sub(r'[\x00-\x1f\x7f"\\]', "", base)
    if not base:
        base = "file"
    return base[:200]


def attachment_path(settings, storage_key: str) -> Path:
    return Path(settings.attachment_dir) / storage_key


def store_attachment(
    session: Session,
    task_id: uuid.UUID,
    actor_id: uuid.UUID,
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    settings,
) -> TaskAttachment:
    if not data:
        raise ApiError(
            400,
            "validation_error",
            "Request validation failed",
            [{"field": "file", "message": "the uploaded file is empty"}],
        )
    if len(data) > settings.max_attachment_bytes:
        raise ApiError(413, "payload_too_large", "The uploaded file is too large")

    attachment_id = uuid.uuid4()
    storage_key = f"{task_id}/{attachment_id}"
    path = attachment_path(settings, storage_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    attachment = TaskAttachment(
        id=attachment_id,
        task_id=task_id,
        filename=sanitize_filename(filename),
        content_type=(content_type or "application/octet-stream")[:255],
        size_bytes=len(data),
        storage_key=storage_key,
        uploaded_by=actor_id,
        created_at=utcnow(),
    )
    session.add(attachment)
    session.commit()
    return attachment


def delete_attachment_files(settings, storage_keys: list[str]) -> None:
    for key in storage_keys:
        path = attachment_path(settings, key)
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            continue
        try:
            path.parent.rmdir()
        except OSError:
            pass
