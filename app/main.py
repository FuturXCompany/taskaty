"""The FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.engine import Engine

from .api import analytics, auth, comments, health, jobs, notifications, projects, tasks, time_entries, users, workspaces
from .config import Settings
from .db import Base, make_engine, make_sessionmaker
from .errors import ApiError, register_exception_handlers
from .jobs.scheduler import start_scheduler, stop_scheduler

VERSION = "1.0.0"


def _resolve_static_dir(settings: Settings) -> Path | None:
    """Locate the compiled single-page app bundle, if one has been built."""
    candidates: list[Path] = []
    if settings.static_dir:
        candidates.append(Path(settings.static_dir))
    root = Path(__file__).resolve().parent.parent
    candidates.append(root / "static")
    candidates.append(root / "frontend" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = engine or make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.is_production:
            Base.metadata.create_all(engine)
        scheduler_task = None
        if settings.alert_scheduler_enabled:
            scheduler_task = start_scheduler(app)
        try:
            yield
        finally:
            if scheduler_task is not None:
                await stop_scheduler(scheduler_task)

    app = FastAPI(title="Taskaty", version=VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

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

    static_dir = _resolve_static_dir(settings)
    app.state.static_dir = static_dir

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise ApiError(404, "not_found", "Resource not found")
        if static_dir is None:
            raise ApiError(404, "not_found", "Resource not found")
        if full_path:
            candidate = (static_dir / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(static_dir):
                return FileResponse(candidate)
        return FileResponse(static_dir / "index.html")

    return app


app = create_app()
