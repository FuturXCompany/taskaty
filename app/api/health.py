from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(request: Request):
    settings = request.app.state.settings
    try:
        session = request.app.state.session_factory()
        try:
            session.execute(text("SELECT 1"))
        finally:
            session.close()
    except Exception:
        return JSONResponse(
            status_code=503, content={"status": "degraded", "database": "error"}
        )
    return {"status": "ok", "database": "ok", "version": settings.version}
