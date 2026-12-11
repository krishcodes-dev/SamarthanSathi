"""
Dispatch under concurrency: the `SELECT ... FOR UPDATE` lock must stop double-booking (D4), and
since Phase 6 the request is locked first, then the resource (ADR 0024).

These tests can't use the rolled-back `db_session`: one connection can't race itself. Each HTTP
request gets its own session on its own connection, so the rows are really committed, and each
test deletes what it created.
"""

import asyncio
import threading
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.routes.auth import REFRESH_COOKIE
from app.core.database import get_db
from app.main import app
from app.models.audit import AuditEvent
from app.models.crisis import (
    CrisisRequest,
    DispatchLog,
    InboundMessage,
    Provider,
    RequestStatus,
    Resource,
)
from app.models.user import RefreshToken, Role, User
from app.services import intake as intake_module
from app.services.auth import hash_password
from tests.conftest import TEST_DATABASE_URL, auth_header
from tests.factories import build_request, build_resource

pytestmark = pytest.mark.concurrency

API = "/api/v1"
ORIGIN = {"Origin": "http://localhost:5173"}  # in the default CORS_ORIGINS
STOCK = 5  # the scenario from D4: stock 5 ...
RACERS = 20  # ... and 20 simultaneous single-unit dispatches
REPEATS = 5  # a lock bug can pass once by luck; five rounds make that unlikely
# The request needs more than every racer together could send, so it stays open and only the
# resource's stock limits them (since Phase 6 a fulfilled request refuses further dispatches).
NEED = RACERS + 1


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
    # An admin: these races mix dispatches with stock changes and archives.
    headers = auth_header(Role.ADMIN)
    async with AsyncClient(transport=transport, base_url="http://test", headers=headers) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def committed(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    """A committed request and a resource with STOCK units; both deleted afterwards."""
    request, resource = build_request(quantity=NEED), build_resource(quantity_available=STOCK)
    async with sessionmaker() as session:
        session.add_all([request, resource])
        await session.commit()
    try:
        yield request.id, resource.id
    finally:
        async with sessionmaker() as session:
            # dispatch_logs go with the request (ON DELETE CASCADE), so the resource can go.
            await session.execute(delete(CrisisRequest).where(CrisisRequest.id == request.id))
            await session.execute(delete(Resource).where(Resource.id == resource.id))
            await session.execute(delete(Provider).where(Provider.id == resource.provider_id))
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


# ----- Phase 6: several rows, one lock order -----


@pytest.fixture
async def rows(sessionmaker: async_sessionmaker[AsyncSession]):
    """Commit requests and resources for one test; delete them and their audit events after."""
    made: list[CrisisRequest | Resource] = []

    async def make(*objects: CrisisRequest | Resource) -> list[uuid.UUID]:
        async with sessionmaker() as session:
            session.add_all(objects)
            await session.commit()
        made.extend(objects)
        return [o.id for o in objects]

    yield make
    request_ids = [o.id for o in made if isinstance(o, CrisisRequest)]
    resources = [o for o in made if isinstance(o, Resource)]
    resource_ids = [r.id for r in resources]
    async with sessionmaker() as session:
        await session.execute(
            delete(AuditEvent).where(AuditEvent.entity_id.in_(request_ids + resource_ids))
        )
        await session.execute(delete(CrisisRequest).where(CrisisRequest.id.in_(request_ids)))
        await session.execute(delete(Resource).where(Resource.id.in_(resource_ids)))
        provider_ids = {r.provider_id for r in resources}
        await session.execute(delete(Provider).where(Provider.id.in_(provider_ids)))
        await session.commit()


async def request_state(
    sessionmaker: async_sessionmaker[AsyncSession], request_id: uuid.UUID
) -> tuple[RequestStatus, int, int, list[tuple[str, dict]]]:
    """Status, fulfilled, the sum of its dispatch logs, and its audit trail in write order."""
    async with sessionmaker() as session:
        request = await session.get(CrisisRequest, request_id)
        logged = await session.scalar(
            select(func.coalesce(func.sum(DispatchLog.dispatched_quantity), 0)).where(
                DispatchLog.request_id == request_id
            )
        )
        trail = await session.execute(
            select(AuditEvent.action, AuditEvent.changes)
            .where(AuditEvent.entity_id == request_id)
            .order_by(AuditEvent.id)
        )
        return request.status, request.fulfilled_quantity, logged, [tuple(t) for t in trail]


def became(trail: list[tuple[str, dict]], status: str) -> int:
    return sum(
        1 for action, c in trail if action == "status_changed" and c["after"]["status"] == status
    )


MANY_RESOURCES = 4  # resources dispatching to one request at once
PER_RESOURCE = 3  # dispatches each of them sends
UNITS = 2  # units per dispatch
SMALL_NEED = 5  # met by the third successful dispatch (2 + 2 + 2), long before all 12 are tried


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_many_resources_fill_one_request_exactly_once(client, sessionmaker, rows, round_):
    request_id, *resource_ids = await rows(
        build_request(quantity=SMALL_NEED),
        *(build_resource(quantity_available=100) for _ in range(MANY_RESOURCES)),
    )
    responses = await asyncio.gather(
        *(
            client.post(
                f"{API}/requests/{request_id}/dispatch/{resource_id}", params={"quantity": UNITS}
            )
            for resource_id in resource_ids
            for _ in range(PER_RESOURCE)
        )
    )
    sent = [r for r in responses if r.status_code == 201]
    assert sorted(r.status_code for r in responses) == [201] * 3 + [409] * (
        MANY_RESOURCES * PER_RESOURCE - 3
    )
    status, fulfilled, logged, trail = await request_state(sessionmaker, request_id)
    assert status == RequestStatus.FULFILLED
    assert fulfilled == logged == sum(r.json()["quantity_dispatched"] for r in sent) == 6
    assert became(trail, "fulfilled") == became(trail, "in_progress") == 1
    assert [r.json()["request_status"] for r in sent].count("fulfilled") == 1


DISPATCHES_VS_CANCEL = 10


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_no_dispatch_lands_after_a_cancel(client, sessionmaker, rows, round_):
    request_id, resource_id = await rows(
        build_request(quantity=NEED), build_resource(quantity_available=100)
    )
    dispatch_url = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    calls = [client.post(dispatch_url, params={"quantity": 1}) for _ in range(DISPATCHES_VS_CANCEL)]
    # The cancel goes in the middle of the batch, so dispatches start both before and after it.
    calls.insert(
        DISPATCHES_VS_CANCEL // 2,
        client.post(
            f"{API}/requests/{request_id}/status", json={"status": "cancelled", "reason": "race"}
        ),
    )
    responses = await asyncio.gather(*calls)
    cancel = responses.pop(DISPATCHES_VS_CANCEL // 2)
    assert cancel.status_code == 200
    assert {r.status_code for r in responses} <= {201, 409}

    status, fulfilled, logged, trail = await request_state(sessionmaker, request_id)
    assert status == RequestStatus.CANCELLED
    successes = sum(r.status_code == 201 for r in responses)
    assert fulfilled == logged == successes
    # Audit rows are written under the request's lock, so their order is the commit order:
    # every dispatch comes before the cancel, none after.
    actions = [action for action, _ in trail]
    cancelled_at = next(
        i
        for i, (a, c) in enumerate(trail)
        if a == "status_changed" and c["after"]["status"] == "cancelled"
    )
    assert "dispatched" not in actions[cancelled_at:]
    assert actions.count("dispatched") == successes


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_crossed_duplicates_never_both_succeed(client, sessionmaker, rows, round_):
    a, b = await rows(build_request(), build_request())
    responses = await asyncio.gather(
        client.post(
            f"{API}/requests/{a}/status", json={"status": "duplicate", "duplicate_of": str(b)}
        ),
        client.post(
            f"{API}/requests/{b}/status", json={"status": "duplicate", "duplicate_of": str(a)}
        ),
    )
    assert sorted(r.status_code for r in responses) == [200, 422]  # never both, never a 500
    states = [(await request_state(sessionmaker, r))[0] for r in (a, b)]
    assert sorted(states) == sorted([RequestStatus.DUPLICATE, RequestStatus.NEW])


PAIR_DISPATCHES = 5  # per (request, resource) pair
PAIR_STOCK = 8  # per resource: 2 requests x 5 dispatches = 10 tries, so 2 of them run out


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_crossed_dispatches_never_deadlock(client, sessionmaker, rows, round_):
    r1, r2, x, y = await rows(
        build_request(quantity=NEED),
        build_request(quantity=NEED),
        build_resource(quantity_available=PAIR_STOCK),
        build_resource(quantity_available=PAIR_STOCK),
    )
    # Every request with every resource, interleaved, so locks are taken in every combination.
    pairs = [(r1, x), (r2, y), (r1, y), (r2, x)] * PAIR_DISPATCHES
    responses = await asyncio.gather(
        *(
            client.post(f"{API}/requests/{req}/dispatch/{res}", params={"quantity": 1})
            for req, res in pairs
        )
    )
    codes = [r.status_code for r in responses]
    # A deadlock (40P01) would surface as a 500 from the error handler.
    assert sorted(codes) == [201] * (2 * PAIR_STOCK) + [409] * (len(pairs) - 2 * PAIR_STOCK)

    totals = {}
    for request_id in (r1, r2):
        _, fulfilled, logged, _ = await request_state(sessionmaker, request_id)
        assert fulfilled == logged
        totals[request_id] = fulfilled
    stock_x, logs_x = await stock_and_logs(sessionmaker, x)
    stock_y, logs_y = await stock_and_logs(sessionmaker, y)
    assert (stock_x, stock_y) == (0, 0) and logs_x + logs_y == 2 * PAIR_STOCK
    assert sum(totals.values()) == 2 * PAIR_STOCK


# ----- Phase 6B: stock changes, archive and quantity corrections against dispatch -----

START_STOCK = 10
STOCK_DISPATCHES = 12  # single units: with the write-offs below, some must run out
STOCK_CHANGES = [+3, -4, +2, -5, +1, -2]  # restocks and write-offs, sent among the dispatches


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_stock_changes_and_dispatches_lose_no_update(client, sessionmaker, rows, round_):
    request_id, resource_id = await rows(
        build_request(quantity=NEED), build_resource(quantity_available=START_STOCK)
    )
    dispatch = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    calls = [client.post(dispatch, params={"quantity": 1}) for _ in range(STOCK_DISPATCHES)]
    for i, change in enumerate(STOCK_CHANGES):
        calls.insert(
            2 * i + 1,
            client.post(
                f"{API}/resources/{resource_id}/stock", json={"change": change, "reason": "race"}
            ),
        )
    responses = await asyncio.gather(*calls)
    changes = [r for r in responses if r.request.url.path.endswith("/stock")]
    dispatches = [r for r in responses if "/dispatch/" in r.request.url.path]
    assert {r.status_code for r in changes} <= {200, 409}
    assert {r.status_code for r in dispatches} <= {201, 409}

    applied = sum(
        change for change, r in zip(STOCK_CHANGES, changes, strict=True) if r.status_code == 200
    )
    sent = sum(r.status_code == 201 for r in dispatches)
    stock, logs = await stock_and_logs(sessionmaker, resource_id)
    assert stock == START_STOCK + applied - sent >= 0
    assert logs == sent


ARCHIVE_DISPATCHES = 10


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_no_dispatch_lands_after_an_archive(client, sessionmaker, rows, round_):
    request_id, resource_id = await rows(
        build_request(quantity=NEED), build_resource(quantity_available=100)
    )
    dispatch = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    calls = [client.post(dispatch, params={"quantity": 1}) for _ in range(ARCHIVE_DISPATCHES)]
    calls.insert(ARCHIVE_DISPATCHES // 2, client.post(f"{API}/resources/{resource_id}/archive"))
    responses = await asyncio.gather(*calls)
    archive = responses.pop(ARCHIVE_DISPATCHES // 2)
    assert archive.status_code == 200
    assert {r.status_code for r in responses} <= {201, 409}
    refused = [r.json()["detail"] for r in responses if r.status_code == 409]
    assert all("archived" in detail for detail in refused)

    # Both write their audit event while holding the resource's lock, so the ids are lock order:
    # every logged dispatch's event comes before the archive's.
    async with sessionmaker() as session:
        events = (
            await session.execute(
                select(AuditEvent.id, AuditEvent.action).where(
                    AuditEvent.entity_id.in_([request_id, resource_id]),
                    AuditEvent.action.in_(["dispatched", "resource_archived"]),
                )
            )
        ).all()
    archived_at = next(i for i, action in events if action == "resource_archived")
    dispatched = [i for i, action in events if action == "dispatched"]
    assert all(i < archived_at for i in dispatched)
    stock, logs = await stock_and_logs(sessionmaker, resource_id)
    assert logs == len(dispatched) == sum(r.status_code == 201 for r in responses)
    assert stock == 100 - logs


CORRECTION_NEED = 20
CORRECTION_DISPATCHES = 8  # two units each: 16 in all, short of 20 unless a correction lowers it
CORRECTIONS = [12, 25, 6, 30]


def assert_fulfilled_exactly_when_met(trail: list[tuple[str, dict]], requested: int) -> None:
    """Replay the audit trail. Between transactions an in-progress request is never already met,
    and it becomes fulfilled at most once, in the transaction that met the need."""
    fulfilled, status = 0, "new"
    for i, (action, changes) in enumerate(trail):
        after = changes["after"]
        if action == "dispatched":
            fulfilled = after["fulfilled_quantity"]
        elif action == "quantity_corrected":
            requested = after["requested_quantity"]
        else:
            status = after["status"]
            if status == "fulfilled":
                assert fulfilled >= requested and after["automatic"]
        transaction_ends = i + 1 == len(trail) or trail[i + 1][0] != "status_changed"
        if transaction_ends and status == "in_progress":
            assert fulfilled < requested, f"met but still in progress after event {i}"
    assert became(trail, "fulfilled") <= 1


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_quantity_corrections_and_dispatches_fulfil_once(client, sessionmaker, rows, round_):
    request_id, resource_id = await rows(
        build_request(quantity=CORRECTION_NEED), build_resource(quantity_available=100)
    )
    dispatch = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    calls = [client.post(dispatch, params={"quantity": 2}) for _ in range(CORRECTION_DISPATCHES)]
    for i, value in enumerate(CORRECTIONS):
        calls.insert(
            2 * i + 1,
            client.post(
                f"{API}/requests/{request_id}/quantity", json={"requested_quantity": value}
            ),
        )
    responses = await asyncio.gather(*calls)
    assert {r.status_code for r in responses} <= {200, 201, 409}  # never a 500

    status, fulfilled, logged, trail = await request_state(sessionmaker, request_id)
    assert fulfilled == logged
    assert_fulfilled_exactly_when_met(trail, CORRECTION_NEED)
    assert (status == RequestStatus.FULFILLED) == (became(trail, "fulfilled") == 1)


# ----- refresh: two tabs (ADR 0027) -----

TABS = 2  # two tabs that load at the same moment, each sending the same refresh cookie
PASSWORD = "two tabs, one cookie"  # pragma: allowlist secret (a throwaway test account)


@pytest.fixture
async def signed_in(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[User]:
    """A committed user; deleted afterwards, and their refresh tokens with them (CASCADE)."""
    user = User(
        id=uuid.uuid4(),
        email=f"tabs-{uuid.uuid4().hex[:8]}@example.org",
        password_hash=hash_password(PASSWORD),
        role=Role.DISPATCHER,
    )
    async with sessionmaker() as session:
        session.add(user)
        await session.commit()
    try:
        yield user
    finally:
        async with sessionmaker() as session:
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()


async def test_simultaneous_refreshes_with_one_cookie_keep_the_family(
    client, sessionmaker, signed_in
):
    login = await client.post(
        f"{API}/auth/login", json={"email": signed_in.email, "password": PASSWORD}
    )
    cookie = {"Cookie": f"{REFRESH_COOKIE}={login.cookies[REFRESH_COOKIE]}", **ORIGIN}
    responses = await asyncio.gather(
        *(client.post(f"{API}/auth/refresh", headers=cookie) for _ in range(TABS))
    )
    assert [r.status_code for r in responses] == [200] * TABS
    async with sessionmaker() as session:
        tokens = (
            await session.scalars(select(RefreshToken).where(RefreshToken.user_id == signed_in.id))
        ).all()
    assert len({t.family_id for t in tokens}) == 1
    live = [t for t in tokens if t.revoked_at is None]
    assert len(live) == TABS  # each tab holds a working token: nobody was signed out
    for response in responses:
        again = {"Cookie": f"{REFRESH_COOKIE}={response.cookies[REFRESH_COOKIE]}", **ORIGIN}
        assert (await client.post(f"{API}/auth/refresh", headers=again)).status_code == 200


# ----- Phase 8A: the same message delivered several times at once -----

# Deliveries of one message in each round: under SUBMIT_PER_MINUTE, so the limiter never answers.
DELIVERIES = 8
# Long enough for every delivery to reach the pipeline; it opens as soon as they all have.
GATE_SECONDS = 60


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_the_same_message_at_once_makes_exactly_one_request(
    client, sessionmaker, monkeypatch, round_
):
    """Every delivery passes the already-taken check before any of them commits (the gate holds
    them in the pipeline until all have arrived), so the unique (channel, external_id) alone must
    decide: one 201, the rest 200 with the same request, and no orphan request."""
    gate = threading.Barrier(DELIVERIES, timeout=GATE_SECONDS)
    arrived: list[int] = []
    real_pipeline = intake_module.analyze_submission

    def gated(text, corrections):
        arrived.append(1)
        gate.wait()
        return real_pipeline(text, corrections)

    monkeypatch.setattr(intake_module, "analyze_submission", gated)
    text = f"Medical emergency at Bandra Station, need ambulance, round {round_} {uuid.uuid4().hex}"
    body = {"raw_text": text, "client_message_id": str(uuid.uuid4())}
    try:
        responses = await asyncio.gather(
            *(client.post(f"{API}/requests/submit", json=body) for _ in range(DELIVERIES))
        )
        assert sorted(r.status_code for r in responses) == [200] * (DELIVERIES - 1) + [201]
        assert len({r.json()["id"] for r in responses}) == 1
        assert len(arrived) == DELIVERIES  # all of them really raced
        async with sessionmaker() as session:
            requests = await session.scalar(
                select(func.count()).select_from(CrisisRequest).filter_by(raw_text=text)
            )
            messages = await session.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .filter_by(external_id=body["client_message_id"])
            )
        assert (requests, messages) == (1, 1)
    finally:
        async with sessionmaker() as session:
            # inbound_messages go with the request (ON DELETE CASCADE)
            await session.execute(delete(CrisisRequest).where(CrisisRequest.raw_text == text))
            await session.commit()
