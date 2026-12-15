from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Workday AutoApply AI"
    app_version: str = "0.1.0"
    debug: bool = False

    database_url: str = "sqlite:///./data/app.db"

    # AI provider (OpenAI-compatible)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    # Browser automation
    headless_browser: bool = True
    browser_timeout_seconds: int = 30
    # Optional proxy for Workday requests (e.g. "http://user:pass@host:port").
    # Workday's WAF blocks many datacenter IPs; a residential proxy avoids 429s.
    browser_proxy_url: str = ""

    # Workday credentials used by the automation service
    workday_email: str = ""
    workday_password: str = ""

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
