from __future__ import annotations

import uuid
from typing import Any


def publish(project_id: uuid.UUID, event: str, payload: dict[str, Any] | None = None) -> None:
    """Hook every mutation funnels through. A no-op in v1.0.0 (see docs/architecture.md 9)."""
    return None
