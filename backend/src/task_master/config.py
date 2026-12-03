"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import (
    AliasChoices,
    Field,
    PositiveInt,
    SecretStr,
    StringConstraints,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    """Runtime settings, read from `TASK_MASTER_*` env vars or a `.env` file."""

    model_config = SettingsConfigDict(
        env_prefix="TASK_MASTER_",
        env_file=".env",
        extra="ignore",
    )

    app_name: str = "Task Master API"
    environment: Literal["development", "test", "production"] = "development"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Path every route is served under, e.g. "/api" when the web app and the
    # API share one address (Vercel). Empty: routes start at the root.
    api_prefix: Annotated[str, StringConstraints(pattern=r"^(/[a-z0-9-]+)*$")] = ""
    database_url: SecretStr
    # True behind a connection pooler such as Neon's (serverless hosting):
    # no pool of our own and no prepared-statement cache.
    database_pooled: bool = False
    auth_secret: SecretStr
    access_token_lifetime_seconds: int = 15 * 60
    refresh_token_lifetime_days: int = 30
    auth_rate_limit: str = "5/minute"
    # Every other endpoint, per session (or per IP when signed out).
    api_rate_limit: str = "300/minute"
    api_write_rate_limit: str = "120/minute"
    # All requests from one IP, whatever token they carry. Higher than the
    # per-session budget so people sharing a network are not blocked.
    api_ip_rate_limit: str = "600/minute"
    # Proxies whose X-Forwarded-For is trusted, e.g. the host's load
    # balancer. Empty: the connecting address is the client.
    trusted_proxies: list[str] = []
    login_free_failures: PositiveInt = 5
    login_base_lock_seconds: PositiveInt = 60
    login_max_lock_seconds: PositiveInt = 15 * 60
    login_ip_failures: PositiveInt = 20
    login_ip_window_seconds: PositiveInt = 15 * 60
    completed_task_retention_days: PositiveInt = 90
    # How emails go out. "console" writes them to the log, for development
    # only: a log holding working reset links would let its readers take
    # accounts over. "none" turns password reset off. Unset: "console" in
    # development and tests, "none" in production.
    email_backend: Literal["console", "none"] | None = None
    # The web app's address, for links in emails.
    app_url: str = "http://localhost:5173"
    password_reset_lifetime_minutes: PositiveInt = 30
    # Phone reminders (Web Push). Without both VAPID keys reminders are off.
    # Make a pair with `uv run python -m task_master.push keys`.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    # Bearer token the hourly reminders workflow sends to
    # `/push/send-due`. Unset: that endpoint answers 404.
    cron_secret: SecretStr | None = None
    # Error tracking (Sentry). Unset: errors are only logged.
    sentry_dsn: SecretStr | None = None
    # Which build an error came from; Vercel sets VERCEL_GIT_COMMIT_SHA.
    release: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TASK_MASTER_RELEASE", "VERCEL_GIT_COMMIT_SHA"),
    )

    @property
    def push_enabled(self) -> bool:
        """Whether both VAPID keys are set, so reminders can be sent."""
        return bool(self.vapid_public_key and self.vapid_private_key)

    @model_validator(mode="after")
    def check_production(self) -> Self:
        """Refuse to run production with development defaults."""
        if self.email_backend is None:
            production = self.environment == "production"
            self.email_backend = "none" if production else "console"
        if self.environment != "production":
            return self
        if self.email_backend == "console":
            raise ValueError("Production must not write emails to the log")
        if not self.cors_origins or any(
            not origin.startswith("https://") for origin in self.cors_origins
        ):
            raise ValueError("Production cors_origins must be HTTPS origins")
        if len(self.auth_secret.get_secret_value()) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"Production auth_secret needs at least {MIN_SECRET_LENGTH} characters"
            )
        if (
            self.cron_secret is not None
            and len(self.cron_secret.get_secret_value()) < MIN_SECRET_LENGTH
        ):
            raise ValueError(
                f"Production cron_secret needs at least {MIN_SECRET_LENGTH} characters"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()  # pyright: ignore[reportCallIssue]
