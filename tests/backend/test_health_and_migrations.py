from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[2]

EXPECTED_TABLES = {
    "users",
    "workspaces",
    "workspace_members",
    "projects",
    "milestones",
    "tasks",
    "task_assignees",
    "task_dependencies",
    "task_attachments",
    "task_status_changes",
    "task_approvals",
    "comments",
    "comment_mentions",
    "time_entries",
    "timers",
    "notifications",
}


async def test_healthz_reports_ok(client):
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "version": "1.0.0"}


async def test_healthz_reports_a_database_failure(client, app):
    def broken_session_factory():
        raise RuntimeError("database is down")

    app.state.session_factory = broken_session_factory
    response = await client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "error"}


async def test_unknown_api_routes_use_the_error_envelope(client):
    response = await client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"]


def test_alembic_upgrade_head_creates_the_schema(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "migration.db"
    url = f"sqlite+pysqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", url)

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert EXPECTED_TABLES <= tables
    assert "alembic_version" in tables


def test_migrations_cover_every_model_table(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    import app.models  # noqa: F401
    from app.db import Base

    db_path = tmp_path / "models.db"
    url = f"sqlite+pysqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", url)

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")

    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert set(Base.metadata.tables) <= tables
