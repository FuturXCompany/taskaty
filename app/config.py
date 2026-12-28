from __future__ import annotations

import os
import secrets
from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from the environment (see docs/architecture.md 11.2)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = "sqlite+pysqlite:///./taskaty.db"
    taskaty_secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    taskaty_env: str = "development"
    # First administrator, created at startup when both the email and the password are set
    # (docs/architecture.md 11.2). Leaving both unset skips the bootstrap entirely.
    taskaty_bootstrap_admin_email: str | None = None
    taskaty_bootstrap_admin_password: str | None = None
    taskaty_bootstrap_admin_name: str = "Taskaty Admin"
    access_token_ttl_minutes: int = 720
    attachment_dir: str = "./data/attachments"
    max_attachment_bytes: int = 10 * 1024 * 1024
    reminder_window_hours: int = 24
    upcoming_deadline_days: int = 7
    alert_scheduler_enabled: bool = True
    alert_interval_seconds: int = 900
    alert_initial_delay_seconds: int = 30
    port: int = 8000
    version: str = "1.0.0"

    @model_validator(mode="after")
    def _require_secret_in_production(self) -> Settings:
        if self.taskaty_env == "production" and not os.environ.get("TASKATY_SECRET_KEY"):
            raise ValueError("TASKATY_SECRET_KEY must be set when TASKATY_ENV=production")
        return self

    @property
    def is_test(self) -> bool:
        return self.taskaty_env == "test"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
