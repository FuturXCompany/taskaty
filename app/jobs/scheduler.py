"""The in-process asyncio loop that runs the deadline-alert sweep."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI

from .deadline_alerts import run_deadline_alerts

logger = logging.getLogger("taskaty.scheduler")


def _run_once(app: FastAPI) -> None:
    session = app.state.sessionmaker()
    try:
        run_deadline_alerts(session, reminder_window_hours=app.state.settings.reminder_window_hours)
    finally:
        session.close()


async def _loop(app: FastAPI) -> None:
    settings = app.state.settings
    await asyncio.sleep(settings.alert_initial_delay_seconds)
    while True:
        try:
            await asyncio.to_thread(_run_once, app)
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - defensive logging
            logger.exception("deadline alert sweep failed")
        await asyncio.sleep(settings.alert_interval_seconds)


def start_scheduler(app: FastAPI) -> asyncio.Task:
    return asyncio.create_task(_loop(app), name="taskaty-deadline-alerts")


async def stop_scheduler(task: asyncio.Task) -> None:
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):  # pragma: no cover - shutdown path
        pass
