"""
Application configuration using Pydantic Settings.

Settings are built on first use through `get_settings()`, not at import time, so modules that
import this one (models, services, tests) don't need DATABASE_URL until they touch the database.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/.env, resolved from this file so it doesn't depend on the working directory.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    # Application
    APP_NAME: str = "SamarthanSathi"
    ENV: Literal["development", "staging", "production"] = "development"
    # Off by default: debug mode returns tracebacks and echoes every SQL statement.
    DEBUG: bool = False

    # Database: postgresql+asyncpg://user[:password]@host:port/dbname
    DATABASE_URL: str

    # CORS - Allow all common Vite dev server ports. Set as a JSON list in the environment.
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://localhost:5176",
        "http://localhost:5177",
        "http://localhost:5178",
    ]

    # API
    API_V1_PREFIX: str = "/api/v1"

    # Look up unknown places on OSM Nominatim. Off: no message text leaves the server, and only the
    # local landmark table is used (tests and offline runs).
    GEOCODING_EXTERNAL_ENABLED: bool = True

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them. Tests can call `get_settings.cache_clear()`."""
    return Settings()
