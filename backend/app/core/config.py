"""
Application configuration using Pydantic Settings.

Settings are built on first use through `get_settings()`, not at import time, so modules that
import this one (models, services, tests) don't need DATABASE_URL until they touch the database.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

# HS256 wants a key at least as long as its 256-bit hash (RFC 7518 §3.2): 32 bytes.
MIN_JWT_SECRET_BYTES = 32
# Signs tokens outside production, so local runs and the docker job need no setup. Published here,
# so production refuses it (and anything shorter than MIN_JWT_SECRET_BYTES).
DEV_JWT_SECRET = "dev-only-jwt-secret-never-used-in-production"  # pragma: allowlist secret

# backend/.env, resolved from this file so it doesn't depend on the working directory.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    # Application
    APP_NAME: str = "SamarthanSathi"
    ENV: Literal["development", "staging", "production"] = "development"
    # Off by default: debug mode returns tracebacks and echoes every SQL statement.
    DEBUG: bool = False

    # Database: any PostgreSQL URL, e.g. postgresql+asyncpg://user@localhost/db locally, or a hosted
    # one as given, like Neon's postgresql://…?sslmode=require&channel_binding=require. Stored in
    # asyncpg form (`to_asyncpg_url`); Alembic derives its own with `to_psycopg2_url`.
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

    # Proxies in front of the app that append the client address to X-Forwarded-For. 0: use the
    # socket peer (local runs, tests). 3 on Render, measured: [client-sent…, client, Cloudflare
    # edge, Render load balancer]; anything left of the client can be forged (ADR 0023).
    TRUSTED_PROXY_HOPS: int = 0

    # Signs the access tokens (ADR 0027). Required in production: without it the app doesn't start,
    # so Render keeps serving the previous version. Elsewhere DEV_JWT_SECRET stands in.
    JWT_SECRET: str | None = None

    # The refresh cookie's Secure flag. Chrome, Firefox and Playwright accept a Secure cookie from
    # http://localhost; if a local browser drops it (Safari), set false in backend/.env. Production
    # refuses false.
    REFRESH_COOKIE_SECURE: bool = True

    @property
    def jwt_secret(self) -> str:
        return self.JWT_SECRET or DEV_JWT_SECRET

    @field_validator("DATABASE_URL")
    @classmethod
    def _asyncpg_url(cls, value: str) -> str:
        return to_asyncpg_url(value)

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )


# Query parameters only libpq understands; asyncpg refuses them. `sslmode` becomes asyncpg's `ssl`
# (same values: disable … verify-full). Channel binding has no asyncpg equivalent and is dropped:
# the connection is still TLS, as `ssl` asks.
LIBPQ_ONLY_PARAMS = ("sslmode", "channel_binding")


def _postgres_url(url: str) -> URL:
    parsed = make_url(url)
    if parsed.get_backend_name() not in ("postgresql", "postgres"):
        raise ValueError("DATABASE_URL must be a PostgreSQL URL")
    return parsed


def to_asyncpg_url(url: str) -> str:
    """Any PostgreSQL URL as the app's asyncpg URL: driver set, sslmode → ssl, libpq-only params
    removed. Already-asyncpg URLs pass through unchanged."""
    parsed = _postgres_url(url)
    query = {k: v for k, v in parsed.query.items() if k not in LIBPQ_ONLY_PARAMS}
    if "sslmode" in parsed.query:
        query.setdefault("ssl", parsed.query["sslmode"])
    return parsed.set(drivername="postgresql+asyncpg", query=query).render_as_string(
        hide_password=False
    )


def to_psycopg2_url(url: str) -> str:
    """The same database as a psycopg2 (libpq) URL for Alembic: asyncpg's ssl → sslmode."""
    parsed = _postgres_url(url)
    query = dict(parsed.query)
    if "ssl" in query:
        query.setdefault("sslmode", query.pop("ssl"))
    return parsed.set(drivername="postgresql+psycopg2", query=query).render_as_string(
        hide_password=False
    )


def check_production_auth(settings: Settings) -> None:
    """Refuse to run production without a real signing key or with an insecure cookie. A plain
    RuntimeError, not a pydantic one: pydantic's message would echo the settings' values (the
    database URL, a too-short secret) into the log."""
    if settings.ENV != "production":
        return
    secret = settings.JWT_SECRET
    if not secret or len(secret.encode()) < MIN_JWT_SECRET_BYTES:
        raise RuntimeError(
            f"JWT_SECRET must be set to at least {MIN_JWT_SECRET_BYTES} bytes in production "
            "(docs/deploy.md)"
        )
    if secret == DEV_JWT_SECRET or not settings.REFRESH_COOKIE_SECURE:
        raise RuntimeError("Production needs its own JWT_SECRET and a Secure refresh cookie")


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them. Tests can call `get_settings.cache_clear()`."""
    settings = Settings()
    check_production_auth(settings)
    return settings
