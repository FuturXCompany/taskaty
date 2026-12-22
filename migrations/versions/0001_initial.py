"""Add the indexes declared by the ORM models.

Revision ID: 0002_add_indexes
Revises: 0001_initial
Create Date: 2026-01-05 00:00:00
"""
from __future__ import annotations

from alembic import op

revision = "0002_add_indexes"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

# Indexes the models declare that the initial schema does not create yet.
NEW_INDEXES: list[tuple[str, str, list[str]]] = [
    ("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"]),
    ("ix_workspace_members_user_id", "workspace_members", ["user_id"]),
    ("ix_projects_workspace_id", "projects", ["workspace_id"]),
    ("ix_milestones_project_id", "milestones", ["project_id"]),
    ("ix_tasks_project_due", "tasks", ["project_id", "due_date"]),
    ("ix_tasks_parent", "tasks", ["parent_task_id"]),
    ("ix_tasks_milestone", "tasks", ["milestone_id"]),
    ("ix_task_attachments_task_id", "task_attachments", ["task_id"]),
    ("ix_task_status_changes_task_id", "task_status_changes", ["task_id"]),
    ("ix_task_approvals_task_id", "task_approvals", ["task_id"]),
    ("ix_comments_task_id", "comments", ["task_id"]),
    ("ix_time_entries_task_id", "time_entries", ["task_id"]),
    ("ix_time_entries_user_id", "time_entries", ["user_id"]),
    ("ix_timers_task_id", "timers", ["task_id"]),
    ("ix_notifications_user_id", "notifications", ["user_id"]),
]

# The initial schema named these three after their columns; the models use shorter names.
RENAMED_INDEXES: list[tuple[str, str]] = [
    ("ix_tasks_project_due_date", "tasks"),
    ("ix_tasks_parent_task_id", "tasks"),
    ("ix_tasks_milestone_id", "tasks"),
]


def upgrade() -> None:
    for name, table in RENAMED_INDEXES:
        op.drop_index(name, table_name=table)
    for name, table, columns in NEW_INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _columns in reversed(NEW_INDEXES):
        op.drop_index(name, table_name=table)
    op.create_index("ix_tasks_project_due_date", "tasks", ["project_id", "due_date"])
    op.create_index("ix_tasks_parent_task_id", "tasks", ["parent_task_id"])
    op.create_index("ix_tasks_milestone_id", "tasks", ["milestone_id"])
