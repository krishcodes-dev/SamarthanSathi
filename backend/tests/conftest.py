"""
Shared fixtures.

Every test runs against `samarthansathi_test`, never the dev database. The schema comes from
`alembic upgrade head` once per session. Each test runs inside one connection's transaction that is
rolled back at the end; the app's session joins it through SAVEPOINTs, so route commits stay
inside the test. Outbound network calls are blocked for every test.

`client` is signed in as a dispatcher; a module that needs an admin overrides the `role` fixture.
`anon_client` sends no token.
"""

import os
import socket
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import rate_limit
from app.core.config import get_settings
from app.core.database import get_db, get_engine, get_sessionmaker
from app.core.rate_limit import ALL_LIMITS
from app.models.user import Role
from app.services.auth import create_access_token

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
# A fixed signing key, so tests can mint tokens. Not a secret: it signs nothing outside the tests.
TEST_JWT_SECRET = "test-only-jwt-secret-padded-to-32-bytes"  # pragma: allowlist secret
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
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


# Where the limiter's clock stands at the start of every test: the middle of a window, so a burst
# of limit + 1 calls can't straddle a window's edge and start a fresh count halfway through.
PINNED_CLOCK = 1000 * rate_limit.WINDOW_SECONDS + rate_limit.WINDOW_SECONDS / 2


@pytest.fixture(autouse=True)
def fresh_rate_limits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Every test starts with empty rate-limit counters (the suite sends far more than a minute's
    worth of requests from one address) and the limiter's clock stopped mid-window. A test that
    needs time to pass asks for this fixture and moves the clock: `fresh_rate_limits[0] += …`."""
    for limit in ALL_LIMITS:
        limit.reset()
    now = [PINNED_CLOCK]
    monkeypatch.setattr(rate_limit, "clock", lambda: now[0])
    return now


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


# The users the test tokens name. No row is needed: an access token is trusted until it expires.
TEST_USER_IDS = {
    Role.ADMIN: uuid.UUID("00000000-0000-4000-8000-00000000a0a0"),
    Role.DISPATCHER: uuid.UUID("00000000-0000-4000-8000-00000000d0d0"),
}


def auth_header(
    role: Role, user_id: uuid.UUID | None = None, issued_at: datetime | None = None
) -> dict[str, str]:
    """A bearer token for `role`. `issued_at` in the past makes one that expires sooner."""
    token = create_access_token(
        user_id or TEST_USER_IDS[role], role, TEST_JWT_SECRET, issued_at or datetime.now(UTC)
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def role() -> Role:
    """Who `client` is signed in as. Override in a module for an admin."""
    return Role.DISPATCHER


@pytest.fixture
async def transport(db_session: AsyncSession) -> AsyncIterator[ASGITransport]:
    """The app, with get_db replaced by the rolled-back test session."""

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        # Same contract as app.core.database.get_db: roll back if the route raised.
        try:
            yield db_session
        except Exception:
            await db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    # raise_app_exceptions=False: an unhandled error becomes a 500 response, as in production.
    yield ASGITransport(app=app, raise_app_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture
async def client(transport: ASGITransport, role: Role) -> AsyncIterator[AsyncClient]:
    """HTTP client for the app, signed in as `role`."""
    headers = auth_header(role)
    async with AsyncClient(transport=transport, base_url="http://test", headers=headers) as c:
        yield c


@pytest.fixture
async def anon_client(transport: ASGITransport) -> AsyncIterator[AsyncClient]:
    """HTTP client for the app with no token: a reporter, or anyone on the internet."""
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
