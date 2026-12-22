"""Hook for future real-time delivery; a no-op in this release."""

from __future__ import annotations

import uuid


def publish(project_id: uuid.UUID, event: str, payload: dict | None = None) -> None:
    """Publish a domain event. Clients poll the REST API in this release."""
    return None
