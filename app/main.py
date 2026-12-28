from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .api import (
    analytics,
    auth,
    comments,
    health,
    jobs,
    notifications,
    projects,
    tasks,
    time_entries,
    users,
    workspaces,
)
from .config import Settings, get_settings
from .db import create_engine_from_settings, create_session_factory
from .errors import ApiError, register_error_handlers
from .jobs.scheduler import start_scheduler
from .security import configure_password_hasher
from .services.bootstrap import bootstrap_admin

logger = logging.getLogger("taskaty")


def _run_migrations(settings: Settings) -> None:
    ini = Path("alembic.ini")
    if not ini.is_file():
        return
    try:
        from alembic import command
        from alembic.config import Config

        config = Config(str(ini))
        # configparser treats % as interpolation, so a URL-encoded password must be escaped.
        config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
        command.upgrade(config, "head")
    except Exception:  # pragma: no cover - startup should not fail on a migration retry
        logger.warning("Could not run database migrations at startup", exc_info=True)


def _mount_spa(app: FastAPI) -> None:
    static_dir = Path(__file__).resolve().parent.parent / "static"
    index = static_dir / "index.html"
    if not index.is_file():
        return
    root = static_dir.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path in {"api", "healthz"}:
            raise ApiError(404, "not_found", "Resource not found")
        candidate = (static_dir / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(root)):
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_password_hasher(settings.taskaty_env)
    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler_task = None
        if settings.taskaty_env != "test":
            _run_migrations(settings)
        # The first administrator, when the environment asks for one. It runs after the
        # migrations so the users table exists, and it is idempotent, so every restart of
        # the container is safe.
        bootstrap_admin(settings, session_factory)
        if settings.taskaty_env != "test" and settings.alert_scheduler_enabled:
            scheduler_task = start_scheduler(app)
        try:
            yield
        finally:
            if scheduler_task is not None:
                scheduler_task.cancel()

    app = FastAPI(
        title="Taskaty",
        version=settings.version,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(workspaces.router)
    app.include_router(projects.router)
    app.include_router(tasks.router)
    app.include_router(comments.router)
    app.include_router(time_entries.router)
    app.include_router(notifications.router)
    app.include_router(analytics.router)
    app.include_router(jobs.router)

    _mount_spa(app)
    return app


app = create_app()
