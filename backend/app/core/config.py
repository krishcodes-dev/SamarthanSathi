"""
Application configuration using Pydantic Settings.

Settings are built on first use through `get_settings()`, not at import time, so modules that
import this one (models, services, tests) don't need DATABASE_URL until they touch the database.
"""

import os
import re
import ssl
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

# HS256 wants a key at least as long as its 256-bit hash (RFC 7518 §3.2): 32 bytes.
MIN_JWT_SECRET_BYTES = 32
# Signs tokens outside production, so local runs and the docker job need no setup. Published here,
# so production refuses it (and anything shorter than MIN_JWT_SECRET_BYTES).
DEV_JWT_SECRET = "dev-only-jwt-secret-never-used-in-production"  # pragma: allowlist secret

# Telegram's rule for a webhook's secret_token: 1-256 of A-Z, a-z, 0-9, _ and -. At least 32 here,
# so it can't be guessed: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` gives 43.
TELEGRAM_SECRET_PATTERN = re.compile(r"[A-Za-z0-9_-]{32,256}")

# The WhatsApp channel's settings: all four or none (check_whatsapp).
WHATSAPP_SETTINGS = (
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
)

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

    # The Telegram bot (ADR 0033): its token from BotFather and the secret Telegram sends back with
    # every update. Both or neither: without them the channel is off (the webhook answers 404 and
    # nothing is sent). Only ever in Render's environment, never in a file.
    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_WEBHOOK_SECRET: str | None = None
    # Telegram's Bot API. Tests and the local click-through point it at a fake.
    TELEGRAM_API_BASE: str = "https://api.telegram.org"
    # Where Telegram reaches this API; the webhook is registered at its path. None: not registered.
    PUBLIC_API_URL: str | None = None

    # WhatsApp Cloud API (ADR 0034): the system user's access token, the Meta app's secret (it
    # signs every webhook POST), the verify token Meta's webhook setup sends back, and the test
    # number's phone number id. All four or none: without them both webhook routes answer 404 and
    # nothing is sent. Only ever in Render's environment, never in a file.
    WHATSAPP_ACCESS_TOKEN: str | None = None
    WHATSAPP_APP_SECRET: str | None = None
    WHATSAPP_VERIFY_TOKEN: str | None = None
    WHATSAPP_PHONE_NUMBER_ID: str | None = None
    # Meta's Graph API. Tests and the local click-through point it at a fake.
    WHATSAPP_API_BASE: str = "https://graph.facebook.com"

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.TELEGRAM_BOT_TOKEN and self.TELEGRAM_WEBHOOK_SECRET)

    @property
    def whatsapp_enabled(self) -> bool:
        return all(getattr(self, name) for name in WHATSAPP_SETTINGS)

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

# sslmode values that ask for TLS. With any of them both drivers verify in full, whatever the URL
# says: the certificate must chain to a trusted CA and name the host (verify-full). Neon's URLs say
# `require`, which on its own checks nothing. Other modes (disable, allow, prefer) pass through:
# the local and CI databases have no TLS.
TLS_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})
# The system CA bundle from Debian's and Ubuntu's ca-certificates: the API image (python:3.11-slim)
# and the GitHub runner that runs the nightly reset.
SYSTEM_CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"
# libpq 11 added channel binding (SCRAM-SHA-256-PLUS), which Neon supports.
LIBPQ_CHANNEL_BINDING_VERSION = 110000


def ca_bundle() -> str:
    """The CA file both drivers verify the database against: SSL_CERT_FILE if set, else the
    system bundle, else Python's default. Not libpq's `sslrootcert=system`: the psycopg2-binary
    wheel's own OpenSSL looks for that in a build directory that doesn't exist in the image."""
    candidates = (
        os.environ.get("SSL_CERT_FILE"),
        SYSTEM_CA_BUNDLE,
        ssl.get_default_verify_paths().cafile,
    )
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise RuntimeError("No CA bundle to verify the database's TLS: install ca-certificates")


def asyncpg_engine_args(url: str) -> tuple[str, dict[str, Any]]:
    """The app engine's URL and connect_args. A URL asking for TLS loses its `ssl` parameter and
    gets a verifying SSL context instead (certificate chain and host name: verify-full)."""
    parsed = make_url(url)
    if parsed.query.get("ssl") not in TLS_SSLMODES:
        return url, {}
    context = ssl.create_default_context(cafile=ca_bundle())  # CERT_REQUIRED, check_hostname
    query = {k: v for k, v in parsed.query.items() if k != "ssl"}
    return parsed.set(query=query).render_as_string(hide_password=False), {"ssl": context}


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
    if query.get("sslmode") in TLS_SSLMODES:
        query.update(sslmode="verify-full", sslrootcert=ca_bundle())
        if _libpq_version() >= LIBPQ_CHANNEL_BINDING_VERSION:
            query["channel_binding"] = "require"
    return parsed.set(drivername="postgresql+psycopg2", query=query).render_as_string(
        hide_password=False
    )


def _libpq_version() -> int:
    import psycopg2  # here, not at the top: only Alembic and the tests need libpq

    return psycopg2.__libpq_version__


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


def check_telegram(settings: Settings) -> None:
    """Both Telegram values or neither, and a secret Telegram accepts that can't be guessed. In
    production one without the other refuses to start; elsewhere the channel just stays off. The
    messages name the settings, never their values."""
    token, secret = settings.TELEGRAM_BOT_TOKEN, settings.TELEGRAM_WEBHOOK_SECRET
    if bool(token) != bool(secret) and settings.ENV == "production":
        raise RuntimeError(
            "Set both TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET, or neither (docs/deploy.md)"
        )
    if secret and not TELEGRAM_SECRET_PATTERN.fullmatch(secret):
        raise RuntimeError(
            "TELEGRAM_WEBHOOK_SECRET must be 32 to 256 characters of A-Z, a-z, 0-9, _ and -"
        )


def check_whatsapp(settings: Settings) -> None:
    """All four WhatsApp values or none. In production some without the others refuses to start;
    elsewhere the channel just stays off. The message names the missing settings, never a value."""
    missing = [name for name in WHATSAPP_SETTINGS if not getattr(settings, name)]
    if missing and len(missing) < len(WHATSAPP_SETTINGS) and settings.ENV == "production":
        raise RuntimeError(
            f"Set all four WhatsApp settings or none; missing: {', '.join(missing)} "
            "(docs/deploy.md)"
        )


@lru_cache
def get_settings() -> Settings:
    """Build settings once and reuse them. Tests can call `get_settings.cache_clear()`."""
    settings = Settings()
    check_production_auth(settings)
    check_telegram(settings)
    check_whatsapp(settings)
    return settings
