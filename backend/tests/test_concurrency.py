"""
Dispatch under concurrency: the `SELECT ... FOR UPDATE` lock must stop double-booking (D4).

These tests can't use the rolled-back `db_session`: one connection can't race itself. Each HTTP
request gets its own session on its own connection, so the rows are really committed, and each
test deletes what it created.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import get_db
from app.main import app
from app.models.crisis import CrisisRequest, DispatchLog, Resource
from tests.conftest import TEST_DATABASE_URL
from tests.factories import build_request, build_resource

pytestmark = pytest.mark.concurrency

API = "/api/v1"
STOCK = 5  # the scenario from D4: stock 5 ...
RACERS = 20  # ... and 20 simultaneous single-unit dispatches
REPEATS = 5  # a lock bug can pass once by luck; five rounds make that unlikely


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    # NullPool: every session opens its own connection, so the dispatches really run in parallel.
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    await engine.dispose()


@pytest.fixture
async def client(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncClient]:
    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def committed(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    """A committed request and a resource with STOCK units; both deleted afterwards."""
    request, resource = build_request(), build_resource(quantity_available=STOCK)
    async with sessionmaker() as session:
        session.add_all([request, resource])
        await session.commit()
    try:
        yield request.id, resource.id
    finally:
        async with sessionmaker() as session:
            # dispatch_logs go with them (ON DELETE CASCADE).
            await session.execute(delete(CrisisRequest).where(CrisisRequest.id == request.id))
            await session.execute(delete(Resource).where(Resource.id == resource.id))
            await session.commit()


async def stock_and_logs(
    sessionmaker: async_sessionmaker[AsyncSession], resource_id: uuid.UUID
) -> tuple[int, int]:
    async with sessionmaker() as session:
        stock = await session.scalar(
            select(Resource.quantity_available).where(Resource.id == resource_id)
        )
        logs = await session.scalar(
            select(func.count()).select_from(DispatchLog).filter_by(resource_id=resource_id)
        )
    return stock, logs


async def test_single_dispatch_succeeds(client, sessionmaker, committed):
    """Control: with nothing to race, a dispatch on this setup works."""
    request_id, resource_id = committed
    response = await client.post(
        f"{API}/requests/{request_id}/dispatch/{resource_id}", params={"quantity": 1}
    )
    assert response.status_code == 201
    assert await stock_and_logs(sessionmaker, resource_id) == (STOCK - 1, 1)


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_concurrent_dispatches_never_oversell(client, sessionmaker, committed, round_):
    request_id, resource_id = committed
    url = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    responses = await asyncio.gather(
        *(client.post(url, params={"quantity": 1}) for _ in range(RACERS))
    )
    codes = sorted(r.status_code for r in responses)
    assert codes == [201] * STOCK + [409] * (RACERS - STOCK)
    assert await stock_and_logs(sessionmaker, resource_id) == (0, STOCK)
