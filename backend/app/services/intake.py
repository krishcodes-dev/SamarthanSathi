"""
Intake (gameplan 8.1, ADR 0030): every channel's messages become requests here, through the same
pipeline. A channel adapter (the web submit route now; Telegram and WhatsApp in 8B and 8C) builds
an InboundText and calls `intake`.

Idempotent on (channel, external_id): a message delivered twice, or several times at once, makes
one request. The request and its inbound_messages row are written in one transaction, so a delivery
that fails partway leaves nothing, and its retry creates the request.
"""

import uuid
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crisis import Channel, CrisisRequest, InboundMessage, MessageKind, RequestStatus
from app.models.feedback import ReporterCorrection
from app.schemas.base import has_control_characters
from app.schemas.crisis import SubmitCorrections
from app.services.live import EventKind, announce
from app.services.outbox import REPLY_CHANNELS, enqueue
from app.services.pipeline import InvalidMessage, analyze_submission
from app.services.reference_codes import new_code
from app.services.reporter_messages import acknowledgement
from app.utils.logger import log_request_processing

# Draws of a fresh reference code before giving up. With a thousand codes stored, one draw
# collides about once in 10^9; five in a row means the generator is broken, not unlucky.
MAX_CODE_ATTEMPTS = 5


class MessageConflict(Exception):
    """This (channel, external_id) was already taken with a different text: a 409."""


class NoFreeCode(RuntimeError):
    """MAX_CODE_ATTEMPTS codes in a row were taken."""


@dataclass(frozen=True)
class InboundText:
    """One message from a channel, as its adapter hands it over."""

    channel: Channel
    external_id: str  # the channel's message id; the web form's client_message_id
    sender: str | None  # who to reply to on the channel; None for the web
    text: str
    corrections: SubmitCorrections | None = None  # the web form's only


async def _already_taken(db: AsyncSession, message: InboundText) -> CrisisRequest | None:
    """The request this message already made, if any. The same id with another text is a
    conflict, not a redelivery."""
    request = await db.scalar(
        select(CrisisRequest)
        .join(InboundMessage, InboundMessage.request_id == CrisisRequest.id)
        .where(InboundMessage.channel == message.channel)
        .where(InboundMessage.external_id == message.external_id)
    )
    if request is not None and request.raw_text != message.text:
        raise MessageConflict(
            f"Message {message.external_id} was already received with a different text"
        )
    return request


async def unused_code(db: AsyncSession) -> str:
    """A reference code no request has yet.

    ponytail: checked by a read, so two requests drawing the same new code in the same instant
    would both pass and the second insert fails with a 500 (and its retry succeeds). At 1 in 10^12
    per pair that is left alone; a savepoint around the insert would close it.
    """
    for _ in range(MAX_CODE_ATTEMPTS):
        code = new_code()
        if await db.scalar(select(CrisisRequest.id).where(CrisisRequest.reference_code == code)):
            continue
        return code
    raise NoFreeCode(f"{MAX_CODE_ATTEMPTS} reference codes in a row were taken")


async def intake(db: AsyncSession, message: InboundText) -> tuple[CrisisRequest, bool]:
    """The request for this message, and whether this call created it. Raises InvalidMessage (not
    a crisis message) and MessageConflict."""
    # A chat's text skips the request schemas; Postgres refuses a NUL, so a delivery would fail on
    # every retry.
    if has_control_characters(message.text):
        raise InvalidMessage(["The message contains control characters"])
    # A redelivery: answer with what the first one made, without running the pipeline again.
    existing = await _already_taken(db, message)
    if existing is not None:
        return existing, False
    # End the read's transaction: none stays open while the pipeline runs (up to seconds, with
    # geocoding). A commit, not a rollback, so objects already in the session stay loaded.
    await db.commit()

    # Validate, extract, resolve the location once, score, correct; off the event loop.
    submission = await run_in_threadpool(analyze_submission, message.text, message.corrections)

    # One transaction from here. The indexed columns copy values from the same objects as the
    # JSON, so matching uses the corrected values.
    extraction, urgency = submission.extraction, submission.urgency
    request = CrisisRequest(
        id=uuid.uuid4(),
        raw_text=message.text,
        channel=message.channel,
        reference_code=await unused_code(db),
        extraction=extraction.model_dump(exclude_none=True),
        urgency_analysis=urgency.model_dump(exclude_none=True),
        urgency_score=urgency.score,
        urgency_level=urgency.level,
        need_type=extraction.need_type,
        latitude=extraction.latitude,
        longitude=extraction.longitude,
        # A quantity of 0 means none was found: the column only holds a real need (CHECK > 0).
        requested_quantity=extraction.quantity if extraction.quantity else None,
        status=RequestStatus.NEW,
    )
    db.add(request)
    if submission.original is not None and message.corrections is not None:
        original_extraction, original_urgency = submission.original
        db.add(
            ReporterCorrection(
                request=request,
                corrected=message.corrections.model_dump(mode="json", exclude_none=True),
                original_extraction=original_extraction.model_dump(exclude_none=True),
                original_urgency=original_urgency.model_dump(exclude_none=True),
            )
        )
    await db.flush()

    # Claim the message. If another delivery of it is in flight, Postgres waits for that one's
    # transaction: committed, this inserts nothing; rolled back, this one claims it.
    claimed = await db.scalar(
        insert(InboundMessage)
        .values(
            channel=message.channel,
            external_id=message.external_id,
            sender=message.sender,
            request_id=request.id,
        )
        .on_conflict_do_nothing(constraint="uq_inbound_messages_channel_external_id")
        .returning(InboundMessage.id)
    )
    if claimed is None:
        # Another delivery won: drop this one's request and answer with the winner's.
        await db.rollback()
        winner = await _already_taken(db, message)
        assert winner is not None  # the conflicting row is committed, so it is visible now
        return winner, False

    if message.channel in REPLY_CHANNELS and message.sender:
        # The reporter's acknowledgement, in this transaction: it exists exactly when the request
        # does (a losing delivery rolled back above takes nothing with it).
        await enqueue(
            db,
            key=f"ack:{request.id}",
            channel=message.channel,
            recipient=message.sender,
            kind=MessageKind.ACKNOWLEDGEMENT,
            text=acknowledgement(request.reference_code, message.channel),
            request_id=request.id,
        )
    announce(db, EventKind.REQUEST_CREATED, request.id)
    await db.commit()
    await db.refresh(request)

    log_request_processing(
        request_id=str(request.id),
        channel=message.channel.value,
        need_type=extraction.need_type,
        urgency_level=urgency.level,
        message_length=len(message.text),
    )
    return request, True
