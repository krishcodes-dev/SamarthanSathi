"""
Shared fixtures.

Every test runs against `samarthansathi_test`, never the dev database. The schema comes from
`alembic upgrade head` once per session. Each test runs inside one connection's transaction that is
rolled back at the end; the app's session joins it through SAVEPOINTs, so route commits stay
inside the test. Outbound network calls are blocked for every test.
"""

import os
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.database import get_db, get_engine, get_sessionmaker
from app.core.rate_limit import ALL_LIMITS

TEST_DB_NAME = "samarthansathi_test"
DEV_DB_NAME = "samarthansathi_dev"  # backend/.env names this one; tests swap it for TEST_DB_NAME
BACKEND_DIR = Path(__file__).resolve().parents[1]

# Point DATABASE_URL at the test database before anything builds settings or an engine. The host,
# user and password come from DATABASE_URL (environment or backend/.env). Only the dev name is
# swapped; any other name is left alone so the guard below refuses it.
_url = make_url(get_settings().DATABASE_URL)
if _url.database == DEV_DB_NAME:
    _url = _url.set(database=TEST_DB_NAME)
os.environ["DATABASE_URL"] = _url.render_as_string(hide_password=False)
# No message text goes to Nominatim from tests. The network blocker below still backs this up.
os.environ["GEOCODING_EXTERNAL_ENABLED"] = "false"
get_settings.cache_clear()
get_engine.cache_clear()
get_sessionmaker.cache_clear()
TEST_DATABASE_URL = get_settings().DATABASE_URL

# Guard: tests create, commit and delete rows. Abort before any connection unless the target is
# exactly the test database.
if make_url(TEST_DATABASE_URL).database != TEST_DB_NAME:
    pytest.exit(
        f"refusing to run: DATABASE_URL names {make_url(TEST_DATABASE_URL).database!r}, "
        f"tests only run on {TEST_DB_NAME!r}"
    )

from app.main import app  # noqa: E402  (imported after DATABASE_URL points at the test DB)

# Hosts tests may connect to: the database and loopback. Everything else is the internet.
# ponytail: a remote test DB host is allowed by name only; resolve it here if CI ever needs it.
ALLOWED_HOSTS = {make_url(TEST_DATABASE_URL).host, "localhost", "127.0.0.1", "::1"}


class NetworkBlocked(BaseException):
    """Raised on an outbound connection. A BaseException, so `except Exception` can't swallow it
    (the geocoder catches every Exception and would hide the call)."""


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_getaddrinfo(host, *args, **kwargs):
        if host not in ALLOWED_HOSTS:
            raise NetworkBlocked(f"test tried to resolve {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    def check(sock: socket.socket, address) -> None:
        if sock.family == socket.AF_UNIX:
            return
        if address[0] not in ALLOWED_HOSTS:
            raise NetworkBlocked(f"test tried to connect to {address!r}")

    def guarded_connect(self, address):
        check(self, address)
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        check(self, address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


@pytest.fixture(autouse=True)
def fresh_rate_limits() -> None:
    """Every test starts with empty rate-limit counters: the suite sends far more than a minute's
    worth of requests from one address."""
    for limit in ALL_LIMITS:
        limit.reset()


@pytest.fixture(scope="session", autouse=True)
def migrated_schema() -> None:
    """Build the schema with the real migrations, once. Never `create_all`."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is rolled back after the test.

    The engine is per test because pytest-asyncio gives each test its own event loop, and asyncpg
    connections can't move between loops. NullPool keeps that cheap: one connection, then gone.
    """
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """HTTP client for the app, with get_db replaced by the rolled-back test session."""

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        # Same contract as app.core.database.get_db: roll back if the route raised.
        try:
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    # raise_app_exceptions=False: an unhandled error becomes a 500 response, as in production.
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
