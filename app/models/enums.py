"""Enumerations shared by the ORM models and the API schemas."""

from __future__ import annotations

from enum import Enum


class GlobalRole(str, Enum):
    ADMIN = "admin"
    PROJECT_MANAGER = "project_manager"
    MEMBER = "member"


class WorkspaceRole(str, Enum):
    OWNER = "owner"
    MANAGER = "manager"
    MEMBER = "member"


class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    UNDER_REVIEW = "under_review"
    COMPLETED = "completed"


class TaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class NotificationType(str, Enum):
    DEADLINE_REMINDER = "deadline_reminder"
    OVERDUE = "overdue"
    REVIEW_REQUESTED = "review_requested"
    MENTION = "mention"
    TASK_ASSIGNED = "task_assigned"
    APPROVAL_RECORDED = "approval_recorded"
    STATUS_CHANGED = "status_changed"


class TimeEntrySource(str, Enum):
    MANUAL = "manual"
    TIMER = "timer"
