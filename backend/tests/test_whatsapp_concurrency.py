"""
The WhatsApp webhook with committed rows (gameplan 8.4): Meta delivering the same message several
times at once makes one request and one acknowledgement.
"""

# The committed-rows fixtures (client, sessionmaker) are imported from the Telegram module and
# named as parameters, which ruff reads as redefinitions.
# ruff: noqa: F811

import asyncio
import json
import threading
import uuid

import pytest
from sqlalchemy import delete, func, select

from app.models.crisis import CrisisRequest, InboundMessage, OutboundMessage
from app.services import intake as intake_module
from tests.test_telegram_concurrency import (  # noqa: F401  (the fixtures)
    DELIVERIES,
    GATE_SECONDS,
    REPEATS,
    client,
    sessionmaker,
)
from tests.test_whatsapp import WEBHOOK, message, payload, signed, value

pytestmark = pytest.mark.concurrency


async def counts(sessionmaker, user: str) -> tuple[int, int, int]:
    async with sessionmaker() as session:
        inbound = select(InboundMessage.request_id).where(InboundMessage.sender == user)
        requests = await session.scalar(
            select(func.count()).select_from(CrisisRequest).where(CrisisRequest.id.in_(inbound))
        )
        messages = await session.scalar(
            select(func.count()).select_from(InboundMessage).filter_by(sender=user)
        )
        sent = await session.scalar(
            select(func.count()).select_from(OutboundMessage).filter_by(recipient=user)
        )
    return requests, messages, sent


async def clean_up(sessionmaker, user: str) -> None:
    async with sessionmaker() as session:
        inbound = select(InboundMessage.request_id).where(InboundMessage.sender == user)
        await session.execute(delete(CrisisRequest).where(CrisisRequest.id.in_(inbound)))
        await session.execute(delete(OutboundMessage).where(OutboundMessage.recipient == user))
        await session.commit()


@pytest.mark.parametrize("round_", range(REPEATS))
async def test_the_same_message_at_once_makes_one_request_and_one_message(
    client,
    sessionmaker,
    whatsapp_on,
    monkeypatch,
    round_,
):
    """Every delivery passes the already-taken check before any commits (the gate holds them in
    the pipeline until all have arrived): the unique (channel, external_id) alone decides."""
    gate = threading.Barrier(DELIVERIES, timeout=GATE_SECONDS)
    real_pipeline = intake_module.analyze_submission

    def gated(text, corrections):
        gate.wait()
        return real_pipeline(text, corrections)

    monkeypatch.setattr(intake_module, "analyze_submission", gated)
    # A number of its own each round: the phone number is the sender, and the rows are committed.
    phone = f"91{uuid.uuid4().int % 10**10:010d}"
    body = payload(value(message(f"Need 3 ambulances at Bandra Station, round {round_}",
                                 id=f"wamid.{uuid.uuid4().hex}", phone=phone)))  # fmt: skip
    raw = json.dumps(body).encode()
    try:
        responses = await asyncio.gather(
            *(client.post(WEBHOOK, content=raw, headers=signed(raw)) for _ in range(DELIVERIES))
        )
        assert [r.status_code for r in responses] == [200] * DELIVERIES
        assert await counts(sessionmaker, phone) == (1, 1, 1)
    finally:
        await clean_up(sessionmaker, phone)
