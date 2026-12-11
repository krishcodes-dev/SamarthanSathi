"""
The Telegram webhook with committed rows (gameplan 8.3, 8.5): the same update delivered several
times at once makes one request and one acknowledgement; and the webhook's 200 doesn't wait for
Telegram's sendMessage.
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

from app.core.database import get_db
from app.main import app
from app.models.crisis import Channel, CrisisRequest, InboundMessage, OutboundMessage
from app.services import intake as intake_module
from app.services.outbox import Sent, sender
from tests.conftest import TEST_DATABASE_URL, TEST_WEBHOOK_SECRET

pytestmark = pytest.mark.concurrency

WEBHOOK = "/api/v1/channels/telegram/webhook"
SECRET = {"X-Telegram-Bot-Api-Secret-Token": TEST_WEBHOOK_SECRET}
DELIVERIES = 8  # Telegram retrying an update the API was slow to answer, several times over
REPEATS = 5  # a race can pass once by luck; five rounds make that unlikely
GATE_SECONDS = (
    60  # far longer than every delivery needs to reach the pipeline, even on a slow runner
)


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


def update(text: str, chat: int, message_id: int = 1) -> dict:
    return {
        "update_id": message_id,
        "message": {
            "message_id": message_id,
            "chat": {"id": chat, "type": "private"},
            "text": text,
        },
    }


async def counts(sessionmaker: async_sessionmaker[AsyncSession], chat: int) -> tuple[int, int, int]:
    """Requests, inbound messages and outbound messages for this chat."""
    async with sessionmaker() as session:
        inbound = select(InboundMessage.request_id).where(InboundMessage.sender == str(chat))
        requests = await session.scalar(
            select(func.count()).select_from(CrisisRequest).where(CrisisRequest.id.in_(inbound))
        )
        messages = await session.scalar(
            select(func.count()).select_from(InboundMessage).filter_by(sender=str(chat))
        )
        sent = await session.scalar(
            select(func.count()).select_from(OutboundMessage).filter_by(recipient=str(chat))
        )
    return requests, messages, sent


async def clean_up(sessionmaker: async_sessionmaker[AsyncSession], chat: int) -> None:
    async with sessionmaker() as session:
        inbound = select(InboundMessage.request_id).where(InboundMessage.sender == str(chat))
        # Inbound and outbound rows go with their request (ON DELETE CASCADE); replies have none.
        await session.execute(delete(CrisisRequest).where(CrisisRequest.id.in_(inbound)))
        await session.execute(delete(OutboundMessage).where(OutboundMessage.recipient == str(chat)))
        await session.commit()


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_the_same_update_at_once_makes_one_request_and_one_message(
    client, sessionmaker, telegram_on, monkeypatch, round_
):
    """Every delivery passes the already-taken check before any commits (the gate holds them in
    the pipeline until all have arrived): the unique (channel, external_id) alone decides, and the
    losers' acknowledgements roll back with their requests."""
    gate = threading.Barrier(DELIVERIES, timeout=GATE_SECONDS)
    real_pipeline = intake_module.analyze_submission

    def gated(text, corrections):
        gate.wait()
        return real_pipeline(text, corrections)

    monkeypatch.setattr(intake_module, "analyze_submission", gated)
    chat = 900_000_000 + uuid.uuid4().int % 10**8
    body = update(f"Need 3 ambulances at Bandra Station, round {round_}", chat)
    try:
        responses = await asyncio.gather(
            *(client.post(WEBHOOK, json=body, headers=SECRET) for _ in range(DELIVERIES))
        )
        assert [r.status_code for r in responses] == [200] * DELIVERIES
        assert await counts(sessionmaker, chat) == (1, 1, 1)
    finally:
        await clean_up(sessionmaker, chat)


class Held:
    """A Telegram that doesn't answer until released."""

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.sent: list[tuple[str, str]] = []

    async def send(self, to: str, text: str):
        await self.release.wait()
        self.sent.append((to, text))
        return Sent()


async def test_the_webhook_answers_without_waiting_for_the_send(client, sessionmaker, telegram_on):
    held = Held()
    sender.start(sessionmaker, {Channel.TELEGRAM: held})  # autostart, as in production
    chat = 900_000_000 + uuid.uuid4().int % 10**8
    try:
        response = await asyncio.wait_for(
            client.post(WEBHOOK, json=update("/help", chat), headers=SECRET), timeout=60
        )
        assert response.status_code == 200
        assert held.sent == [] and not sender.idle  # the send is still waiting on Telegram
        held.release.set()
        await sender.settle()
        assert [to for to, _ in held.sent] == [str(chat)]
        assert sender.idle
    finally:
        sender.stop()
        await clean_up(sessionmaker, chat)
