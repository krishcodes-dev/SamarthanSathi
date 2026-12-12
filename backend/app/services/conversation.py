"""
What the chat channels (Telegram, WhatsApp) share when they answer a reporter: a reply as an outbox
row, the demo notice on a sender's first reply, the per-sender limit, and the status answers.

Every reply is keyed on the message it answers, so a redelivered update never answers twice. The
sender is the channel's reply address (a Telegram chat id, a WhatsApp user id): kept as
inbound_messages.sender and outbound_messages.recipient only.
"""

import logging
import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import RateLimit
from app.models.crisis import Channel, CrisisRequest, InboundMessage, MessageKind, OutboundMessage
from app.services import report_status
from app.services.outbox import enqueue
from app.services.reporter_messages import DEMO_NOTICE, NOT_FOUND, no_reports, status_line, too_many

logger = logging.getLogger(__name__)

# An inbound message sent longer ago than this is a replay, not a delivery: ignored. Meta retries a
# webhook for at most 7 days and Telegram keeps an undelivered update for 24 hours, so no genuine
# delivery is this old (ADR 0035).
MAX_INBOUND_AGE = timedelta(days=7)

# Reports listed by a bare status request, newest first: enough for anyone's recent reports,
# short in a chat.
STATUS_LIST_LIMIT = 5


async def reply(db: AsyncSession, channel: Channel, to: str, key: str, text: str) -> None:
    """One reply, committed. The first thing a sender ever hears also carries the demo notice."""
    if DEMO_NOTICE not in text and not await db.scalar(
        select(OutboundMessage.id)
        .where(OutboundMessage.channel == channel)
        .where(OutboundMessage.recipient == to)
        .limit(1)
    ):
        text = f"{text}\n\n{DEMO_NOTICE}"
    await enqueue(db, key=key, channel=channel, recipient=to, kind=MessageKind.REPLY, text=text)
    await db.commit()


def too_old(channel: Channel, sent_at: int | None) -> bool:
    """Whether a message sent at `sent_at` (Unix seconds) is past the cutoff. Without a time it is
    handled as before. Logs the channel only: nothing about the sender or the text."""
    if sent_at is None or time.time() - sent_at <= MAX_INBOUND_AGE.total_seconds():
        return False
    logger.info("A %s message older than the inbound cutoff was ignored", channel.value)
    return True


async def over_limit(
    db: AsyncSession, limit: RateLimit, channel: Channel, sender: str, message_id: str
) -> bool:
    """Count one message from `sender`. Over the limit nothing more is done with it, and the
    sender hears so once a window (the first message past it)."""
    count = limit.tally(sender)
    if count == limit.limit + 1:
        await reply(db, channel, sender, f"limit:{channel.value}:{message_id}", too_many())
    return count > limit.limit


async def status_answer(db: AsyncSession, channel: Channel, sender: str, typed_code: str) -> str:
    """With a code: that report. Without: this sender's latest reports on this channel."""
    if typed_code:
        report = await report_status.by_code(db, typed_code)
        if report is None:
            return NOT_FOUND
        found = await report_status.standing(db, report)
        return status_line(found.code, found.status, found.merged)
    reports = (
        await db.scalars(
            select(CrisisRequest)
            .join(InboundMessage, InboundMessage.request_id == CrisisRequest.id)
            .where(InboundMessage.channel == channel)
            .where(InboundMessage.sender == sender)
            .order_by(CrisisRequest.created_at.desc(), CrisisRequest.id)
            .limit(STATUS_LIST_LIMIT)
        )
    ).all()
    if not reports:
        return no_reports(channel)
    lines = []
    for report in reports:
        found = await report_status.standing(db, report)
        lines.append(status_line(found.code, found.status, found.merged))
    return "Your latest reports, newest first:\n" + "\n".join(lines)
