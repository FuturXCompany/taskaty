"""Attachment upload, metadata persistence, download and file cleanup."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import Settings
from ..db import as_utc, utcnow
from ..errors import ApiError, field_error, validation_error
from ..models import Task, TaskAttachment, User
from ..schemas.task import AttachmentOut

_UNSAFE = re.compile(r"[\x00-\x1f\x7f]")


def sanitise_filename(filename: str | None) -> str:
    candidate = (filename or "").replace("\\", "/").split("/")[-1]
    candidate = _UNSAFE.sub("", candidate).strip()
    if not candidate:
        candidate = "file"
    return candidate[:255]


def save_attachment(
    session: Session,
    task: Task,
    uploader: User,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    settings: Settings,
) -> TaskAttachment:
    if not data:
        raise validation_error([field_error("file", "file must not be empty")])
    if len(data) > settings.max_attachment_bytes:
        raise ApiError(413, "payload_too_large", "Attachment exceeds the maximum allowed size")

    attachment_id = uuid.uuid4()
    storage_key = f"{task.id}/{attachment_id}"
    path = Path(settings.attachment_dir) / storage_key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    attachment = TaskAttachment(
        id=attachment_id,
        task_id=task.id,
        filename=sanitise_filename(filename),
        content_type=content_type or "application/octet-stream",
        size_bytes=len(data),
        storage_key=storage_key,
        uploaded_by=uploader.id,
        created_at=utcnow(),
    )
    session.add(attachment)
    session.commit()
    return attachment


def attachment_path(settings: Settings, attachment: TaskAttachment) -> Path:
    return Path(settings.attachment_dir) / attachment.storage_key


def serialize_attachment(attachment: TaskAttachment) -> AttachmentOut:
    return AttachmentOut(
        id=attachment.id,
        task_id=attachment.task_id,
        filename=attachment.filename,
        content_type=attachment.content_type,
        size_bytes=attachment.size_bytes,
        uploaded_by=attachment.uploaded_by,
        created_at=as_utc(attachment.created_at),
    )
