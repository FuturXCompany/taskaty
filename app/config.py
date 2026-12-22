"""Application settings, read from environment variables."""

from __future__ import annotations

import secrets

from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET_KEY = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    """Runtime configuration for the Taskaty service.

    Every field maps to an environment variable of the same name in upper case
    (``database_url`` <- ``DATABASE_URL``).
    """

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    database_url: str = "sqlite+pysqlite:///./taskaty.db"
    taskaty_secret_key: str | None = None
    taskaty_env: str = "development"
    access_token_ttl_minutes: int = 720
    attachment_dir: str = "./data/attachments"
    max_attachment_bytes: int = 10 * 1024 * 1024
    reminder_window_hours: int = 24
    upcoming_deadline_days: int = 7
    alert_scheduler_enabled: bool = True
    alert_interval_seconds: int = 900
    alert_initial_delay_seconds: int = 30
    port: int = 8000
    static_dir: str | None = None
    cors_origins: str = "*"

    @property
    def is_production(self) -> bool:
        return self.taskaty_env.lower() == "production"

    @property
    def is_test(self) -> bool:
        return self.taskaty_env.lower() == "test"

    def resolved_secret_key(self) -> str:
        """Return the JWT signing key, refusing to start in production without one."""
        if self.taskaty_secret_key:
            return self.taskaty_secret_key
        if self.is_production:
            raise RuntimeError("TASKATY_SECRET_KEY must be set when TASKATY_ENV=production")
        return _DEV_SECRET_KEY

    def cors_origin_list(self) -> list[str]:
        raw = (self.cors_origins or "*").strip()
        if raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
