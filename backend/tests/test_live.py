"""Live updates over SSE (gameplan 7.3, ADR 0028): published after the commit only, a kind and
an id and nothing else, the dispatcher policy, the heartbeat, the end at token expiry, the cap."""

import asyncio
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.api.routes.stream import STREAM_HEADERS
from app.models.crisis import Resource
from app.models.user import Role
from app.services import live
from app.services.auth import decode_access_token
from app.services.live import EventKind, LiveEvent, announce, broker, event_stream
from tests.conftest import TEST_JWT_SECRET, auth_header
from tests.factories import create_request, create_resource

API = "/api/v1"


@pytest.fixture
def events() -> Iterator[asyncio.Queue[LiveEvent]]:
    """A subscriber, as an open stream would be."""
    queue = broker.subscribe()
    yield queue
    broker.unsubscribe(queue)


def drain(queue: asyncio.Queue[LiveEvent]) -> list[LiveEvent]:
    out = []
    while not queue.empty():
        out.append(queue.get_nowait())
    return out


# ----- after the commit, never after a rollback -----


async def test_a_subscriber_sees_an_event_after_the_commit(db_session, events):
    request_id = (await create_request(db_session)).id
    await db_session.get(Resource, request_id)  # a query, so a transaction is open, as in a route
    announce(db_session, EventKind.REQUEST_CHANGED, request_id)
    assert drain(events) == []  # nothing before the commit
    await db_session.commit()
    assert drain(events) == [LiveEvent(EventKind.REQUEST_CHANGED, request_id)]


async def test_a_rollback_publishes_nothing(db_session, events):
    await db_session.get(Resource, uuid.uuid4())  # a transaction is open, as in a route
    announce(db_session, EventKind.REQUEST_CHANGED, uuid.uuid4())
    await db_session.rollback()
    await db_session.commit()  # a later commit doesn't bring the dropped event back
    assert drain(events) == []


async def test_announcing_outside_a_transaction_is_refused(db_session):
    with pytest.raises(RuntimeError, match="inside the transaction"):
        announce(db_session, EventKind.REQUEST_CHANGED, uuid.uuid4())


async def test_the_same_event_twice_in_one_commit_goes_out_once(db_session, events):
    await db_session.get(Resource, uuid.uuid4())
    request_id = uuid.uuid4()
    announce(db_session, EventKind.REQUEST_CHANGED, request_id)
    announce(db_session, EventKind.REQUEST_CHANGED, request_id)
    await db_session.commit()
    assert len(drain(events)) == 1


# ----- the writes a dispatcher sees -----


async def test_a_submit_announces_the_new_request_without_its_text(anon_client, events):
    text = "Need 4 oxygen cylinders at Lilavati, call 9876543210"
    response = await anon_client.post(f"{API}/requests/submit", json={"raw_text": text})
    assert response.status_code == 201
    (sent,) = drain(events)
    assert sent == LiveEvent(EventKind.REQUEST_CREATED, uuid.UUID(response.json()["id"]))
    payload = sent.to_sse()
    assert json.loads(payload.removeprefix("data: ")) == {
        "kind": "request_created",
        "id": response.json()["id"],
    }
    for secret in ("oxygen", "Lilavati", "9876543210"):
        assert secret not in payload


async def test_a_dispatch_announces_the_request_and_the_resource(client, db_session, events):
    request_id = (await create_request(db_session)).id
    resource_id = (await create_resource(db_session)).id
    response = await client.post(
        f"{API}/requests/{request_id}/dispatch/{resource_id}", params={"quantity": 1}
    )
    assert response.status_code == 201
    assert set(drain(events)) == {
        LiveEvent(EventKind.REQUEST_CHANGED, request_id),
        LiveEvent(EventKind.RESOURCE_CHANGED, resource_id),
    }


async def test_a_status_change_and_a_quantity_correction_announce_the_request(
    client, db_session, events
):
    request_id = (await create_request(db_session)).id  # the commits below expire the object
    quantity = await client.post(
        f"{API}/requests/{request_id}/quantity", json={"requested_quantity": 9}
    )
    changed = await client.post(
        f"{API}/requests/{request_id}/status",
        json={"status": "cancelled", "reason": "caller is safe"},
    )
    assert [quantity.status_code, changed.status_code] == [200, 200], changed.json()
    assert drain(events) == [LiveEvent(EventKind.REQUEST_CHANGED, request_id)] * 2


@pytest.mark.parametrize("role", [Role.ADMIN])
async def test_resource_writes_announce_the_resource(client, db_session, events):
    resource_id = (await create_resource(db_session)).id
    base = f"{API}/resources/{resource_id}"
    responses = [
        await client.post(f"{base}/stock", json={"change": 1, "reason": "restocked"}),
        await client.patch(base, json={"location_name": "Bandra West"}),
        await client.post(f"{base}/archive"),
        await client.post(f"{base}/restore"),
    ]
    assert [r.status_code for r in responses] == [200] * 4, [r.json() for r in responses]
    assert drain(events) == [LiveEvent(EventKind.RESOURCE_CHANGED, resource_id)] * 4


async def test_a_refused_write_announces_nothing(client, db_session, events):
    request_id = (await create_request(db_session)).id
    response = await client.post(
        f"{API}/requests/{request_id}/dispatch/{uuid.uuid4()}", params={"quantity": 1}
    )
    assert response.status_code == 404
    assert drain(events) == []


# ----- the stream -----


async def test_the_stream_needs_a_token(anon_client):
    assert (await anon_client.get(f"{API}/stream")).status_code == 401


async def test_the_stream_ends_when_the_token_expires(anon_client, stream_clock):
    """A token with its whole life ahead, so it can't expire before it's checked; the stream's
    clock reads 50 ms before its expiry, then after it."""
    headers = auth_header(Role.DISPATCHER)
    token = headers["Authorization"].removeprefix("Bearer ")
    expires_at = decode_access_token(token, TEST_JWT_SECRET).expires_at
    stream_clock[:] = [expires_at - timedelta(milliseconds=50), expires_at + timedelta(seconds=1)]
    response = await anon_client.get(f"{API}/stream", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    for header, value in STREAM_HEADERS.items():
        assert response.headers[header] == value
    assert response.text == ": connected\n\n"  # no heartbeat after the expiry
    assert broker.open_streams == 0  # it unsubscribed on the way out


async def test_events_reach_the_stream_and_a_heartbeat_fills_the_silence():
    """The clock is a script, not real time: before the expiry for the first 4 readings (the event,
    then one idle wait and its heartbeat, then one more wait), after it from then on. However slow
    the runner, the body is the same."""
    queue = broker.subscribe()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    readings = [expires_at - timedelta(minutes=1)] * 4

    def clock() -> datetime:
        return readings.pop(0) if readings else expires_at + timedelta(seconds=1)

    event = LiveEvent(EventKind.RESOURCE_CHANGED, uuid.uuid4())
    queue.put_nowait(event)
    body = [chunk async for chunk in event_stream(queue, expires_at, clock, heartbeat=0.05)]
    assert body == [": connected\n\n", event.to_sse(), ": heartbeat\n\n"]
    assert broker.open_streams == 0


def test_the_heartbeat_beats_proxy_timeouts():
    assert live.HEARTBEAT_SECONDS == 25


async def test_streams_past_the_cap_get_503(client, monkeypatch):
    monkeypatch.setattr(broker, "max_streams", broker.open_streams)
    response = await client.get(f"{API}/stream")
    assert response.status_code == 503
    assert "Too many live connections" in response.json()["detail"]


def test_ci_loads_exactly_max_streams():
    # The docker job's memory gate opens MAX_STREAMS streams: it must measure the real cap.
    ci = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    lines = [line.strip() for line in ci.read_text().splitlines()]
    assert f"MAX_STREAMS: {live.MAX_STREAMS}" in lines
