"""Application configuration.

Twelve-factor: all configuration comes from environment variables via
pydantic-settings. No hardcoded configuration anywhere in the codebase.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    """Deployment environment."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Root application settings, loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # -- Application ---------------------------------------------------------
    app_name: str = "ShopPilot AI Platform"
    app_env: Environment = Environment.DEVELOPMENT
    app_base_url: str = "http://localhost:3000"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    # -- Security ------------------------------------------------------------
    app_secret_key: SecretStr = SecretStr("")
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    session_ttl_minutes: int = Field(default=720, ge=15)
    encryption_key: SecretStr = SecretStr("")
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",  # admin dashboard (direct)
            "http://localhost:8080",  # admin dashboard + widget via nginx ingress
        ]
    )
    csrf_cookie_name: str = "shoppilot_csrf"
    session_cookie_name: str = "shoppilot_session"

    # -- Media storage --------------------------------------------------------
    # Directory for uploaded tenant assets (logos). Relative paths resolve
    # against the working directory; Docker mounts a volume here.
    media_root: str = "./data/media"

    # -- Database ------------------------------------------------------------
    database_url: str = "postgresql+asyncpg://shoppilot:shoppilot@localhost:5432/shoppilot"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # -- Cache / broker ------------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"

    # -- Logging -------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json_format: bool = True

    # -- Observability -------------------------------------------------------
    sentry_dsn: str = ""
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "shoppilot-backend"

    # -- LLM defaults (system-level fallbacks; tenant creds live encrypted) --
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"

    # -- Rate limiting -------------------------------------------------------
    rate_limit_requests: int = Field(default=120, ge=1)
    rate_limit_window_seconds: int = 60
    rate_limit_backend: str = "memory"  # memory | redis (redis for multi-replica prod)

    @field_validator("app_env", mode="before")
    @classmethod
    def _coerce_env(cls, value: object) -> object:
        if isinstance(value, str):
            return value.lower()
        return value

    @property
    def is_production(self) -> bool:
        """True when running against a production environment."""
        return self.app_env is Environment.PRODUCTION

    @property
    def is_development(self) -> bool:
        """True when running in the development environment."""
        return self.app_env is Environment.DEVELOPMENT

    def validate_required_secrets(self) -> None:
        """Fail fast if secrets required for the current environment are missing.

        In production a real APP_SECRET_KEY / JWT_SECRET_KEY is mandatory.
        In development a deterministic insecure default is generated so the
        stack boots out of the box without configuration.
        """
        if self.app_secret_key.get_secret_value() and self.jwt_secret_key.get_secret_value():
            return
        if self.is_production:
            raise RuntimeError(
                "APP_SECRET_KEY and JWT_SECRET_KEY must be set in production. "
                'Generate with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings singleton (dependency-injected via FastAPI)."""
    return Settings()
