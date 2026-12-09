"""Deployment (Phase 5A): hosted database URLs.

Every URL here is made up: no real host, user or password.
"""

import pytest

from app.core.config import Settings, to_asyncpg_url, to_psycopg2_url

HOST = "ep-made-up-123.ap-southeast-1.aws.example.tech"
CREDENTIALS = "demo_owner:s3cr%40t"  # made up  # pragma: allowlist secret
NEON_STYLE = f"postgresql://{CREDENTIALS}@{HOST}/demo?sslmode=require&channel_binding=require"

# ----- database URLs -----


def test_a_neon_style_url_becomes_an_asyncpg_url_with_ssl():
    assert (
        to_asyncpg_url(NEON_STYLE) == f"postgresql+asyncpg://{CREDENTIALS}@{HOST}/demo?ssl=require"
    )


def test_the_alembic_url_is_psycopg2_with_sslmode():
    expected = f"postgresql+psycopg2://{CREDENTIALS}@{HOST}/demo?sslmode=require"
    assert to_psycopg2_url(to_asyncpg_url(NEON_STYLE)) == expected


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://someone@localhost:5432/samarthansathi_dev",
        "postgresql+asyncpg://someone@localhost/samarthansathi_dev",
    ],
)
def test_a_local_asyncpg_url_is_unchanged(url):
    assert to_asyncpg_url(url) == url


def test_postgres_scheme_is_accepted():
    assert to_asyncpg_url("postgres://u@db.example.test/x") == (
        "postgresql+asyncpg://u@db.example.test/x"
    )


def test_a_non_postgres_url_is_refused():
    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings(DATABASE_URL="mysql://u@db.example.test/x")


def test_settings_store_the_asyncpg_form():
    assert Settings(DATABASE_URL=NEON_STYLE).DATABASE_URL == to_asyncpg_url(NEON_STYLE)
