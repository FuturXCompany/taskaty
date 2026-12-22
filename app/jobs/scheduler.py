from __future__ import annotations

import asyncio
import logging

from .deadline_alerts import run_deadline_alerts

logger = logging.getLogger("taskaty.scheduler")


def _run_once(app) -> None:
    session = app.state.session_factory()
    try:
        run_deadline_alerts(session, settings=app.state.settings)
    finally:
        session.close()


async def _loop(app) -> None:
    settings = app.state.settings
    await asyncio.sleep(settings.alert_initial_delay_seconds)
    while True:
        try:
            await asyncio.to_thread(_run_once, app)
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - defensive
            logger.exception("The deadline-alert sweep failed")
        await asyncio.sleep(settings.alert_interval_seconds)


def start_scheduler(app) -> asyncio.Task:
    return asyncio.create_task(_loop(app))
