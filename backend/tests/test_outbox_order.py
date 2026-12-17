"""
The outbox's order, with committed rows and the sender running as in production: messages to one
recipient on one channel go out one at a time in id order, retries included, and a message that
fails for good doesn't hold up the next. Different recipients still send in parallel.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.crisis import Channel, MessageKind, OutboundMessage
from app.services.outbox import Refused, Retry, Sent, enqueue, sender
from tests.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.concurrency

SLOW_SECONDS = 0.3  # long enough that a second send started alongside would finish first
RECIPIENTS = 8  # claims at once from several tasks: the race needed two, eight make it certain
REPEATS = 3  # a race can pass once by luck
DRAIN_TIMEOUT_SECONDS = 10  # far longer than these sends and short retries take


class Recorder:
    """A transport that logs when each send starts and ends. `script` maps a text to its answers,
    one per try, each a (seconds to take, answer); a text without one is sent at once."""

    def __init__(self, script: dict[str, list[tuple[float, object]]] | None = None) -> None:
        self.script = script or {}
        self.events: list[tuple[str, str]] = []
        self.hooks: dict[str, asyncio.Event] = {}  # a text whose send waits for this event

    async def send(self, to: str, text: str):
        self.events.append(("start", text))
        seconds, answer = (self.script.get(text) or [(0.0, Sent())]).pop(0)
        if text in self.hooks:
            await asyncio.wait_for(self.hooks[text].wait(), DRAIN_TIMEOUT_SECONDS)
        await asyncio.sleep(seconds)
        self.events.append(("end", text))
        return answer


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    await engine.dispose()


@pytest.fixture
async def chats(sessionmaker) -> AsyncIterator[list[str]]:
    ids = [str(800_000_000 + uuid.uuid4().int % 10**8) for _ in range(RECIPIENTS)]
    yield ids
    sender.stop()
    async with sessionmaker() as session:
        await session.execute(delete(OutboundMessage).where(OutboundMessage.recipient.in_(ids)))
        await session.commit()


async def write(sessionmaker, *messages: tuple[str, str]) -> None:
    """(recipient, text) rows, in this order, in one transaction."""
    async with sessionmaker() as session:
        for recipient, text in messages:
            await enqueue(
                session,
                key=f"test:{uuid.uuid4()}",
                channel=Channel.TELEGRAM,
                recipient=recipient,
                kind=MessageKind.REPLY,
                text=text,
            )
        await session.commit()


async def drained() -> None:
    """Wait until nothing is running and no retry is scheduled."""
    async with asyncio.timeout(DRAIN_TIMEOUT_SECONDS):
        while not sender.idle:
            await sender.settle()
            await asyncio.sleep(0.01)


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_messages_claimed_at_once_are_all_sent(sessionmaker, chats, round_):
    # Concurrent ORM claims once came back with the primary key in front and the last column
    # dropped, so the sender looked up a transport by row id and sent nothing.
    transport = Recorder()
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await write(sessionmaker, *[(chat, f"to {chat}") for chat in chats])
    await drained()
    assert sorted(text for event, text in transport.events if event == "end") == sorted(
        f"to {chat}" for chat in chats
    )


IN_ORDER = [("start", "first"), ("end", "first"), ("start", "second"), ("end", "second")]


async def test_a_slow_first_message_still_arrives_first(sessionmaker, chats):
    transport = Recorder({"first": [(SLOW_SECONDS, Sent())]})
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await write(sessionmaker, (chats[0], "first"), (chats[0], "second"))
    await drained()
    assert transport.events == IN_ORDER


async def test_the_next_message_waits_for_the_first_ones_retry(sessionmaker, chats):
    transport = Recorder({"first": [(0.0, Retry("Couldn't reach Telegram.", after=0.2))]})
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await write(sessionmaker, (chats[0], "first"), (chats[0], "second"))
    await drained()
    assert transport.events == [("start", "first"), ("end", "first"), *IN_ORDER]


async def test_a_message_that_fails_for_good_lets_the_next_go(sessionmaker, chats):
    transport = Recorder({"first": [(SLOW_SECONDS, Refused("The reporter blocked the bot."))]})
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await write(sessionmaker, (chats[0], "first"), (chats[0], "second"))
    await drained()
    assert transport.events == IN_ORDER


async def test_different_recipients_send_in_parallel(sessionmaker, chats):
    # The first recipient's send can't end until the second's has: one at a time would deadlock.
    transport = Recorder()
    transport.hooks["to A"] = second_done = asyncio.Event()
    real_send = transport.send

    async def send(to: str, text: str):
        answer = await real_send(to, text)
        if text == "to B":
            second_done.set()
        return answer

    transport.send = send  # type: ignore[method-assign]
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await write(sessionmaker, (chats[0], "to A"), (chats[1], "to B"))
    await drained()
    assert transport.events[-1] == ("end", "to A")


async def test_the_startup_sweep_keeps_the_order(sessionmaker, chats):
    await write(sessionmaker, (chats[0], "first"), (chats[0], "second"))  # no sender: left pending
    transport = Recorder({"first": [(SLOW_SECONDS, Sent())]})
    sender.start(sessionmaker, {Channel.TELEGRAM: transport})
    await sender.sweep()
    await drained()
    assert transport.events == IN_ORDER
