"""
The outbox (gameplan 8.5, ADR 0032): rows written with the change, sent after the commit, each
once; claims, retries, 429s and refusals; the startup sweep; nothing scheduled once nothing is
pending. And the status messages: one for every status change a reporter hears about, on every
path that changes a status, never for the web, never with a reason or a note.
"""

import logging
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.models.crisis import (
    Channel,
    CrisisRequest,
    InboundMessage,
    MessageKind,
    MessageState,
    OutboundMessage,
    RequestStatus,
)
from app.services import outbox as outbox_module
from app.services.outbox import (
    EXPIRED,
    OUTBOX_BACKOFF_SECONDS,
    OUTBOX_MAX_ATTEMPTS,
    Refused,
    Retry,
    Sender,
    Sent,
    enqueue,
    outcome,
    sender,
)
from app.services.reporter_messages import STATUS_SENTENCE
from tests.conftest import TEST_BOT_TOKEN, borrowing
from tests.factories import create_request, create_resource

API = "/api/v1"
CHAT = "4242"


async def rows(db_session, **where) -> list[OutboundMessage]:
    query = select(OutboundMessage).filter_by(**where).order_by(OutboundMessage.id)
    fresh = query.execution_options(populate_existing=True)  # the sender's updates, re-read
    return list((await db_session.scalars(fresh)).all())


async def one_message(db_session, key: str = "k1", text: str = "hello") -> int:
    await enqueue(
        db_session,
        key=key,
        channel=Channel.TELEGRAM,
        recipient=CHAT,
        kind=MessageKind.REPLY,
        text=text,
    )
    await db_session.commit()
    (row,) = await rows(db_session, key=key)
    return row.id


class Scripted:
    """A transport that answers from a script and records what it was asked to send."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[str, str]] = []
        self.during_send = None  # an async hook run inside send, before it answers

    async def send(self, to: str, text: str):
        self.sent.append((to, text))
        if self.during_send is not None:
            await self.during_send()
        return self.answers.pop(0) if self.answers else Sent()


def run_with(db_session, transport, *, autostart: bool = False) -> None:
    sender.start(borrowing(db_session), {Channel.TELEGRAM: transport}, autostart=autostart)


async def due_now(db_session, row_id: int) -> None:
    """Time passes: the row's retry is due (the test's transaction keeps now() fixed)."""
    await db_session.execute(
        update(OutboundMessage)
        .where(OutboundMessage.id == row_id)
        .values(next_attempt_at=func.now() - timedelta(seconds=1))
    )
    await db_session.commit()


# ----- written with the change, sent after the commit -----


async def test_a_rolled_back_change_leaves_no_row_and_wakes_nothing(db_session):
    run_with(db_session, Scripted())
    await enqueue(
        db_session,
        key="gone",
        channel=Channel.TELEGRAM,
        recipient=CHAT,
        kind=MessageKind.REPLY,
        text="never",
    )
    assert sender.woken == []  # nothing before the commit
    await db_session.rollback()
    await db_session.commit()  # a later commit doesn't bring it back
    assert await rows(db_session, key="gone") == []
    assert sender.woken == []


async def test_a_key_that_exists_writes_nothing(db_session):
    first = await one_message(db_session, key="same", text="first")
    written = await enqueue(
        db_session,
        key="same",
        channel=Channel.TELEGRAM,
        recipient=CHAT,
        kind=MessageKind.REPLY,
        text="second",
    )
    await db_session.commit()
    assert written is False
    assert [(r.id, r.text) for r in await rows(db_session, key="same")] == [(first, "first")]


async def test_each_message_is_sent_once(db_session):
    transport = Scripted()
    run_with(db_session, transport)
    row_id = await one_message(db_session)
    assert sender.woken == [row_id]
    await sender.run_woken()
    await sender.deliver(row_id)  # again: already sent, so nothing happens
    assert transport.sent == [(CHAT, "hello")]
    (row,) = await rows(db_session, id=row_id)
    assert (row.state, row.attempts, row.last_error) == (MessageState.SENT, 1, None)
    assert row.sent_at is not None
    assert sender.idle and sender.scheduled() == {}


async def test_a_claimed_row_is_not_sent_by_a_second_sender(db_session):
    """While one sender is sending (its claim's lease holds the row), another finds nothing."""
    first = Scripted()
    run_with(db_session, first)
    row_id = await one_message(db_session)
    second_transport = Scripted()
    second = Sender()
    second.start(borrowing(db_session), {Channel.TELEGRAM: second_transport}, autostart=False)

    async def the_other_instance_tries() -> None:
        await second.deliver(row_id)

    first.during_send = the_other_instance_tries
    await sender.run_woken()
    assert len(first.sent) == 1 and second_transport.sent == []
    second.stop()


async def test_timeouts_and_5xx_retry_on_the_backoff_then_give_up(db_session):
    transport = Scripted(*[Retry("Telegram had an error (502).")] * OUTBOX_MAX_ATTEMPTS)
    run_with(db_session, transport)
    row_id = await one_message(db_session)
    waits = []
    for attempt in range(1, OUTBOX_MAX_ATTEMPTS + 1):
        await sender.deliver(row_id)
        (row,) = await rows(db_session, id=row_id)
        assert row.attempts == attempt
        if attempt < OUTBOX_MAX_ATTEMPTS:
            assert row.state is MessageState.PENDING
            assert row.last_error == "Telegram had an error (502)."
            (wait,) = sender.scheduled().values()
            waits.append(round(wait))
            await due_now(db_session, row_id)
    assert waits == list(OUTBOX_BACKOFF_SECONDS)
    assert row.state is MessageState.FAILED
    assert (
        row.last_error == f"Telegram had an error (502). Gave up after {OUTBOX_MAX_ATTEMPTS} tries."
    )
    assert len(transport.sent) == OUTBOX_MAX_ATTEMPTS
    assert sender.scheduled() == {}  # nothing left to retry


async def test_a_retry_is_not_sent_before_its_time(db_session):
    transport = Scripted(Retry("Couldn't reach Telegram."))
    run_with(db_session, transport)
    row_id = await one_message(db_session)
    await sender.deliver(row_id)
    await sender.deliver(row_id)  # the timer hasn't fired: not due yet, so not claimed
    assert len(transport.sent) == 1


async def test_a_429_waits_its_retry_after(db_session):
    run_with(db_session, Scripted(Retry("Telegram asked to slow down.", after=7)))
    row_id = await one_message(db_session)
    await sender.deliver(row_id)
    (wait,) = sender.scheduled().values()
    assert 6 < wait <= 7


async def test_a_refusal_fails_at_once_without_a_retry(db_session):
    transport = Scripted(Refused("The reporter has blocked the bot."))
    run_with(db_session, transport)
    row_id = await one_message(db_session)
    await sender.deliver(row_id)
    (row,) = await rows(db_session, id=row_id)
    assert (row.state, row.attempts) == (MessageState.FAILED, 1)
    assert row.last_error == "The reporter has blocked the bot."
    assert sender.idle and sender.scheduled() == {}


def test_the_outcome_of_each_answer():
    assert outcome(Sent(), 1)[0]["state"] is MessageState.SENT
    assert outcome(Refused("no"), 1) == ({"state": MessageState.FAILED, "last_error": "no"}, None)
    values, wait = outcome(Retry("later", after=3.5), 2)
    assert wait == 3.5 and values["last_error"] == "later" and "state" not in values
    assert outcome(Retry("later"), 1)[1] == OUTBOX_BACKOFF_SECONDS[0]
    final, wait = outcome(Retry("later", after=1), OUTBOX_MAX_ATTEMPTS)
    assert wait is None and final["state"] is MessageState.FAILED


async def test_an_unconfigured_channel_is_left_pending(db_session):
    sender.start(borrowing(db_session), {}, autostart=False)
    row_id = await one_message(db_session)
    await sender.deliver(row_id)
    (row,) = await rows(db_session, id=row_id)
    assert (row.state, row.attempts) == (MessageState.PENDING, 0)


async def test_a_transports_error_is_logged_without_its_message(db_session, caplog):
    class Broken:
        async def send(self, to: str, text: str):
            raise RuntimeError(f"https://api.telegram.org/bot{TEST_BOT_TOKEN}/sendMessage")

    run_with(db_session, Broken())
    caplog.set_level(logging.DEBUG)
    row_id = await one_message(db_session)
    await sender._deliver_logged(row_id)  # what a spawned delivery runs
    assert "RuntimeError" in caplog.text
    assert TEST_BOT_TOKEN not in caplog.text and "api.telegram.org" not in caplog.text


# ----- the startup sweep -----


async def test_the_sweep_sends_leftovers_and_expires_old_rows(db_session):
    transport = Scripted()
    run_with(db_session, transport)
    old = await one_message(db_session, key="old", text="yesterday")
    fresh = await one_message(db_session, key="fresh", text="today")
    later = await one_message(db_session, key="later", text="retry later")
    sender.woken.clear()  # as after a restart: nothing in memory
    await db_session.execute(
        update(OutboundMessage)
        .where(OutboundMessage.id == old)
        .values(created_at=func.now() - outbox_module.OUTBOX_MAX_AGE - timedelta(minutes=1))
    )
    await db_session.execute(
        update(OutboundMessage)
        .where(OutboundMessage.id == later)
        .values(next_attempt_at=func.now() + timedelta(seconds=90))
    )
    await db_session.commit()

    await sender.sweep()
    assert sender.woken == [fresh]
    assert 89 < sender.scheduled()[later] <= 90
    await sender.run_woken()
    assert transport.sent == [(CHAT, "today")]
    (expired,) = await rows(db_session, id=old)
    assert (expired.state, expired.last_error) == (MessageState.FAILED, EXPIRED)


async def test_with_nothing_pending_nothing_is_scheduled(db_session):
    run_with(db_session, Scripted())
    await sender.sweep()
    assert sender.woken == [] and sender.idle and sender.scheduled() == {}


# ----- status messages: every path, exactly one each -----


async def telegram_request(db_session, **values) -> CrisisRequest:
    request = await create_request(db_session, channel=Channel.TELEGRAM, **values)
    db_session.add(
        InboundMessage(
            channel=Channel.TELEGRAM,
            external_id=f"{CHAT}:{uuid.uuid4().int % 10**6}",
            sender=CHAT,
            request_id=request.id,
        )
    )
    await db_session.commit()
    return request


async def messages_for(db_session, request: CrisisRequest) -> list[tuple[MessageKind, str]]:
    return [(r.kind, r.text) for r in await rows(db_session, request_id=request.id)]


def update_for(request: CrisisRequest, status: RequestStatus) -> tuple[MessageKind, str]:
    return (
        MessageKind(status.value),
        f"Report {request.reference_code}: {STATUS_SENTENCE[status]}",
    )


async def test_a_partial_dispatch_says_help_is_on_the_way(client, db_session):
    request = await telegram_request(db_session, quantity=3)
    resource = await create_resource(db_session)
    url = f"{API}/requests/{request.id}/dispatch/{resource.id}"
    response = await client.post(url, params={"quantity": 1, "notes": "NOTE-TEXT driver 9876"})
    assert response.status_code == 201
    assert await messages_for(db_session, request) == [
        update_for(request, RequestStatus.IN_PROGRESS)
    ]
    # A second dispatch changes no status: no second message.
    assert (await client.post(url, params={"quantity": 1})).status_code == 201
    assert len(await messages_for(db_session, request)) == 1


async def test_a_dispatch_that_meets_the_need_sends_both(client, db_session):
    request = await telegram_request(db_session, quantity=2)
    resource = await create_resource(db_session)
    response = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": 2}
    )
    assert response.status_code == 201
    assert await messages_for(db_session, request) == [
        update_for(request, RequestStatus.IN_PROGRESS),
        update_for(request, RequestStatus.FULFILLED),
    ]


async def test_a_quantity_correction_that_fulfils_sends_one(client, db_session):
    request = await telegram_request(
        db_session, quantity=5, fulfilled_quantity=2, status=RequestStatus.IN_PROGRESS
    )
    response = await client.post(
        f"{API}/requests/{request.id}/quantity",
        json={"requested_quantity": 2, "reason": "REASON-TEXT caller rang back"},
    )
    assert response.status_code == 200 and response.json()["status"] == "fulfilled"
    assert await messages_for(db_session, request) == [update_for(request, RequestStatus.FULFILLED)]


S = RequestStatus
REASON = "REASON-TEXT spoke to them"


@pytest.mark.parametrize(
    ("start", "quantity", "fulfilled", "body", "expected"),
    [
        (S.IN_PROGRESS, None, 1, {"status": "fulfilled"}, S.FULFILLED),  # quantity unknown
        (S.NEW, 3, 0, {"status": "cancelled", "reason": REASON}, S.CANCELLED),
        (S.IN_PROGRESS, 3, 1, {"status": "cancelled", "reason": REASON}, S.CANCELLED),
        (S.IN_PROGRESS, 3, 1, {"status": "duplicate"}, S.DUPLICATE),
        (S.FULFILLED, None, 1, {"status": "closed"}, None),  # fulfilled already said it
    ],
    ids=["fulfilled", "cancel-new", "cancel-in-progress", "duplicate", "closed"],
)
async def test_each_manual_change(client, db_session, start, quantity, fulfilled, body, expected):
    request = await telegram_request(
        db_session, status=start, quantity=quantity, fulfilled_quantity=fulfilled
    )
    if body["status"] == "duplicate":
        body = {**body, "duplicate_of": str((await create_request(db_session)).id)}
    response = await client.post(f"{API}/requests/{request.id}/status", json=body)
    assert response.status_code == 200, response.json()
    expected_messages = [] if expected is None else [update_for(request, expected)]
    assert await messages_for(db_session, request) == expected_messages


async def test_a_web_request_gets_no_messages(client, db_session):
    request = await create_request(db_session, quantity=1)  # channel web
    resource = await create_resource(db_session)
    response = await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    assert response.status_code == 201 and response.json()["request_status"] == "fulfilled"
    assert await rows(db_session) == []


async def test_no_reason_or_note_reaches_a_reporter(client, db_session):
    request = await telegram_request(db_session, quantity=4)
    resource = await create_resource(db_session)
    await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource.id}",
        params={"quantity": 1, "notes": "NOTE-TEXT gate 4"},
    )
    await client.post(
        f"{API}/requests/{request.id}/quantity",
        json={"requested_quantity": 3, "reason": "REASON-TEXT recount"},
    )
    await client.post(
        f"{API}/requests/{request.id}/status",
        json={"status": "cancelled", "reason": "REASON-TEXT help came from elsewhere"},
    )
    texts = [text for _, text in await messages_for(db_session, request)]
    assert len(texts) == 2  # in progress, then cancelled
    assert not any("NOTE-TEXT" in t or "REASON-TEXT" in t for t in texts)
    assert not any(request.raw_text in t for t in texts)


async def test_status_messages_are_sent_after_the_commit(client, db_session, outbox):
    request = await telegram_request(db_session, quantity=3)
    resource = await create_resource(db_session)
    await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": 1})
    await sender.run_woken()
    assert outbox.sent == [(CHAT, f"Report {request.reference_code}: Help is on the way.")]
    (row,) = await rows(db_session, request_id=request.id)
    assert row.state is MessageState.SENT


async def test_a_sent_status_tells_the_dashboard(db_session, outbox, client):
    """The request page lists the messages: once one is sent, a live event says so."""
    from app.services.live import EventKind, LiveEvent, broker

    request = await telegram_request(db_session, quantity=3)
    resource = await create_resource(db_session)
    await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": 1})
    queue = broker.subscribe()
    try:
        await sender.run_woken()
        assert queue.get_nowait() == LiveEvent(EventKind.REQUEST_CHANGED, request.id)
    finally:
        broker.unsubscribe(queue)


def test_the_keys_follow_the_gameplan():
    from app.services.outbox import status_key

    rid = "0d6f0f7e-0000-0000-0000-000000000000"
    assert status_key(rid, RequestStatus.IN_PROGRESS) == f"status:{rid}:in_progress"


async def test_a_delivery_started_early_cancels_the_rows_old_timer(db_session):
    run_with(db_session, Scripted())
    row_id = await one_message(db_session)
    sender._later(row_id, 60)
    timer = sender._timers[row_id]
    sender._spawn(row_id)
    await sender.settle()
    assert timer.cancelled()
