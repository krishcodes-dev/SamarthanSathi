"""
The outbox (gameplan 8.5, ADR 0032): every message to a reporter is a row in outbound_messages,
written in the transaction of the change that causes it and handed to the sender after the commit
(the same pattern as live.announce). A rollback drops it, so a message exists exactly when its
change does.

- `enqueue` writes one row. Its unique key makes it idempotent: writing a key that exists does
  nothing, so a redelivered update or a repeated code path never messages anyone twice.
- Status messages need no call at all: every status change writes a status_changed audit row
  (lifecycle.change_status), and the flush listener below adds the message for it. No path can
  change a status without its message.
- `Sender` claims a row (a conditional update, so two instances during a deploy can't both send
  it), sends it through the channel's Transport and records the outcome. Retries are in-process
  timers for those rows only: nothing polls the table, so when nothing is pending nothing runs
  (a poll would keep Neon awake, gameplan section 4). At startup `sweep` sends what was left
  pending and expires rows older than OUTBOX_MAX_AGE.
- Messages to one recipient on one channel go out one at a time, in id order: a row can't be
  claimed while an earlier one to the same address is pending (retries included), and when a row
  is sent or fails for good the next one is woken. Different recipients send in parallel.
  Nothing strands a recipient's queue: a send that raises counts as a retry, any other failure in
  a delivery tries the row again after CLAIM_LEASE, and a pending row that can't be claimed checks
  again then too (or when it is due), so a lost wake-up only delays it.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import event, exists, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction, aliased
from sqlalchemy.orm.util import identity_key

from app.models.audit import AuditEvent
from app.models.crisis import (
    Channel,
    CrisisRequest,
    InboundMessage,
    MessageKind,
    MessageState,
    OutboundMessage,
    RequestStatus,
)
from app.services.live import EventKind, announce
from app.services.reporter_messages import STATUS_MESSAGE_KINDS, status_update

logger = logging.getLogger(__name__)

# Tries per message, the first included. Five spread over the backoff below cover a Telegram
# outage of about 40 minutes; past that the reporter can still ask with /status.
OUTBOX_MAX_ATTEMPTS = 5
# Seconds to wait after each failed try that can be retried (a timeout, a 5xx), one per try but
# the last: short first (a blip), then longer (an outage).
OUTBOX_BACKOFF_SECONDS = (10, 60, 300, 1800)
# How long a claim holds a row: longer than a send can take (the transport's timeout), so a sender
# that died mid-send frees its row for the next startup's sweep, and a live one never loses it.
CLAIM_LEASE = timedelta(minutes=2)
# A message older than this is no use to anyone: a status that has moved on, an acknowledgement
# a day late. The startup sweep marks it failed instead of sending it.
OUTBOX_MAX_AGE = timedelta(hours=24)
EXPIRED = "Not sent within 24 hours, so it was dropped."

# The channels that message a reporter back. The web form has none: its reporter is on the page.
REPLY_CHANNELS = frozenset({Channel.TELEGRAM, Channel.WHATSAPP})

_PENDING = "outbox_rows"  # the session.info key for rows waiting on the commit

# The sender's UPDATE … RETURNING statements skip the ORM's session sync: there are no loaded rows
# to sync, and with it, claims run at once sometimes came back with the primary key in front and
# the last column dropped (seen on SQLAlchemy 2.0.25), so the message was never sent.
NO_SESSION_SYNC = {"synchronize_session": False}


# ----- what a transport answers -----


@dataclass(frozen=True)
class Sent:
    pass


@dataclass(frozen=True)
class Retry:
    """It may work later (a timeout, a 5xx, a 429). `after`: the channel's own wait, if it gave
    one; else the backoff decides."""

    reason: str
    after: float | None = None


@dataclass(frozen=True)
class Refused:
    """It won't work, however often it is tried (the user blocked the bot, no such chat)."""

    reason: str


SendResult = Sent | Retry | Refused


class Transport(Protocol):
    """One channel's way of sending a text to an address. Never raises for an answer the channel
    gives; raises only for a bug."""

    async def send(self, to: str, text: str) -> SendResult: ...


# ----- writing rows, in the change's transaction -----


def _row(**values: Any):  # noqa: ANN202  (a SQLAlchemy insert statement)
    return (
        insert(OutboundMessage)
        .values(**values)
        .on_conflict_do_nothing(constraint="uq_outbound_messages_key")
        .returning(OutboundMessage.id)
    )


async def enqueue(
    db: AsyncSession,
    *,
    key: str,
    channel: Channel,
    recipient: str,
    kind: MessageKind,
    text: str,
    request_id: Any = None,
) -> bool:
    """Write this message unless its key exists, in the session's transaction (begun here if none
    is open); it is sent once that commits, and never if it rolls back. True if this call wrote
    it."""
    row_id = await db.scalar(
        _row(
            key=key,
            channel=channel,
            recipient=recipient,
            kind=kind,
            text=text,
            request_id=request_id,
        )
    )
    if row_id is not None:
        db.sync_session.info.setdefault(_PENDING, []).append(row_id)
    return row_id is not None


def status_key(request_id: Any, status: RequestStatus) -> str:
    return f"status:{request_id}:{status.value}"


@event.listens_for(Session, "after_flush")
def _message_status_changes(session: Session, flush_context: Any) -> None:
    """A status_changed audit row just written: the message for it, in the same transaction, if
    the request came from a channel that replies and the status is one reporters hear about."""
    for row in list(session.new):
        if not (
            isinstance(row, AuditEvent)
            and row.action == "status_changed"
            and row.entity_type == "request"
        ):
            continue
        after = (row.changes or {}).get("after") or {}
        if "status" not in after:
            continue  # change_status always records it; a hand-made row (a test's) may not
        status = RequestStatus(after["status"])
        kind = STATUS_MESSAGE_KINDS.get(status)
        if kind is None:
            continue
        # change_status took the request object, so it is in this session.
        request = session.identity_map.get(identity_key(CrisisRequest, row.entity_id))
        if request is None:
            raise RuntimeError(f"status change for request {row.entity_id} not in the session")
        if request.channel not in REPLY_CHANNELS:
            continue
        # The recipient is the sender of the message that made the request.
        columns = ("key", "channel", "recipient", "request_id", "kind", "text")
        source = (
            select(
                literal(status_key(request.id, status)),
                literal(request.channel, OutboundMessage.channel.type),
                InboundMessage.sender,
                literal(request.id, OutboundMessage.request_id.type),
                literal(kind, OutboundMessage.kind.type),
                literal(status_update(request.reference_code, status)),
            )
            .where(InboundMessage.request_id == request.id)
            .where(InboundMessage.channel == request.channel)
            .where(InboundMessage.sender.is_not(None))
            .limit(1)
        )
        statement = (
            insert(OutboundMessage)
            .from_select(columns, source)
            .on_conflict_do_nothing(constraint="uq_outbound_messages_key")
            .returning(OutboundMessage.id)
        )
        row_id = session.connection().execute(statement).scalar()
        if row_id is not None:
            session.info.setdefault(_PENDING, []).append(row_id)


@event.listens_for(Session, "after_commit")
def _send_after_commit(session: Session) -> None:
    rows = session.info.pop(_PENDING, [])
    if rows:
        sender.wake(rows)


@event.listens_for(Session, "after_soft_rollback")
def _drop_after_rollback(session: Session, previous_transaction: SessionTransaction) -> None:
    # As in live.py: any rollback of the session's transaction; a nested savepoint's leaves the
    # outer rows alone.
    if not previous_transaction.nested:
        session.info.pop(_PENDING, None)


# ----- sending -----


def _earlier_pending() -> Any:  # a SQLAlchemy EXISTS clause
    """An earlier message to the same recipient on the same channel is still pending."""
    earlier = aliased(OutboundMessage)
    return exists().where(
        earlier.channel == OutboundMessage.channel,
        earlier.recipient == OutboundMessage.recipient,
        earlier.id < OutboundMessage.id,
        earlier.state == MessageState.PENDING,
    )


def outcome(result: SendResult, attempts: int) -> tuple[dict[str, Any], float | None]:
    """The row's new values after a try, and the seconds until the next one (None: no next)."""
    match result:
        case Sent():
            return {"state": MessageState.SENT, "sent_at": func.now(), "last_error": None}, None
        case Refused(reason=reason):
            return {"state": MessageState.FAILED, "last_error": reason}, None
        case Retry(reason=reason, after=after):
            if attempts >= OUTBOX_MAX_ATTEMPTS:
                return {
                    "state": MessageState.FAILED,
                    "last_error": f"{reason} Gave up after {attempts} tries.",
                }, None
            wait = after if after is not None else OUTBOX_BACKOFF_SECONDS[attempts - 1]
            return {
                "next_attempt_at": func.now() + timedelta(seconds=wait),
                "last_error": reason,
            }, wait
    raise TypeError(f"not a send result: {result!r}")


SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class Sender:
    """Sends outbox rows in this process. Until `start` (in the app's lifespan) it sends nothing:
    a script's or a test's commits leave their rows pending for the next startup's sweep."""

    def __init__(self) -> None:
        self._sessions: SessionFactory | None = None
        self._transports: dict[Channel, Transport] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._timers: dict[int, asyncio.TimerHandle] = {}
        # With autostart off (tests), woken rows wait here for run_woken().
        self.autostart = True
        self.woken: list[int] = []

    def start(
        self,
        sessions: SessionFactory,
        transports: dict[Channel, Transport],
        *,
        autostart: bool = True,
    ) -> None:
        self.stop()
        self._sessions, self._transports, self.autostart = sessions, dict(transports), autostart

    def stop(self) -> None:
        """Cancel every timer and task; rows stay pending for the next startup's sweep."""
        for timer in self._timers.values():
            timer.cancel()
        for task in self._tasks:
            task.cancel()
        self._timers.clear()
        self._tasks.clear()
        self.woken.clear()
        self._sessions, self._transports = None, {}

    @property
    def idle(self) -> bool:
        """Nothing running and nothing scheduled."""
        return not self._tasks and not self._timers

    def scheduled(self) -> dict[int, float]:
        """Each row waiting for a retry, and the seconds until it."""
        now = asyncio.get_running_loop().time()
        return {row_id: timer.when() - now for row_id, timer in self._timers.items()}

    def wake(self, rows: Iterable[int]) -> None:
        if self._sessions is None:
            return
        if not self.autostart:
            self.woken.extend(rows)
            return
        for row_id in rows:
            self._spawn(row_id)

    async def run_woken(self) -> None:
        """Tests: deliver the woken rows now, one after another."""
        while self.woken:
            await self.deliver(self.woken.pop(0))

    async def settle(self) -> None:
        """Wait for every running delivery (not the timers)."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def _spawn(self, row_id: int) -> None:
        if old := self._timers.pop(row_id, None):
            old.cancel()
        task = asyncio.get_running_loop().create_task(self._deliver_logged(row_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _later(self, row_id: int, seconds: float) -> None:
        if old := self._timers.pop(row_id, None):
            old.cancel()
        loop = asyncio.get_running_loop()
        self._timers[row_id] = loop.call_later(max(seconds, 0.0), self._spawn, row_id)

    async def _deliver_logged(self, row_id: int) -> None:
        try:
            await self.deliver(row_id)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # The type only: a transport's error could carry its URL, and Telegram's has the token.
            logger.error("Outbox: message %s failed to deliver (%s)", row_id, type(error).__name__)
            # A database failure mid-delivery: try again once the claim's lease is over. If the send
            # went through but its outcome wasn't saved, the message goes out twice (ADR 0032).
            if self._sessions is not None:
                self._later(row_id, CLAIM_LEASE.total_seconds())

    async def deliver(self, row_id: int) -> None:
        """Claim the row, send it, record the outcome, and schedule a retry if it needs one."""
        if self._sessions is None:
            return
        async with self._sessions() as db:
            claimed = (
                await db.execute(
                    update(OutboundMessage)
                    .where(OutboundMessage.id == row_id)
                    .where(OutboundMessage.state == MessageState.PENDING)
                    .where(OutboundMessage.next_attempt_at <= func.now())
                    .where(OutboundMessage.channel.in_(list(self._transports)))
                    .where(~_earlier_pending())
                    .values(
                        attempts=OutboundMessage.attempts + 1,
                        next_attempt_at=func.now() + CLAIM_LEASE,
                    )
                    .returning(
                        OutboundMessage.channel,
                        OutboundMessage.recipient,
                        OutboundMessage.text,
                        OutboundMessage.attempts,
                    ),
                    execution_options=NO_SESSION_SYNC,
                )
            ).first()
            until_due = None
            if claimed is None:
                until_due = await db.scalar(
                    select(func.extract("epoch", OutboundMessage.next_attempt_at - func.now()))
                    .where(OutboundMessage.id == row_id)
                    .where(OutboundMessage.state == MessageState.PENDING)
                )
            await db.commit()
        if claimed is None:
            # Sent or failed: nothing to do. Still pending (not due, claimed by another sender, or
            # behind an earlier message): check again when due, or after a lease if it is due now,
            # so a wake-up that never comes can't strand it.
            if until_due is not None:
                wait = float(until_due)
                self._later(row_id, wait if wait > 0 else CLAIM_LEASE.total_seconds())
            return
        if timer := self._timers.pop(row_id, None):
            timer.cancel()  # this try replaces the one it was waiting for
        channel, recipient, text, attempts = claimed
        try:
            result = await self._transports[channel].send(recipient, text)
        except Exception as error:
            # Not an answer the channel gave: retry it like one, so OUTBOX_MAX_ATTEMPTS still ends
            # it. The type only, as above.
            logger.error("Outbox: message %s send raised %s", row_id, type(error).__name__)
            result = Retry(f"The send failed unexpectedly ({type(error).__name__}).")
        values, wait = outcome(result, attempts)
        async with self._sessions() as db:
            request_id = await db.scalar(
                update(OutboundMessage)
                .where(OutboundMessage.id == row_id)
                .values(**values)
                .returning(OutboundMessage.request_id),
                execution_options=NO_SESSION_SYNC,
            )
            if request_id is not None:
                # The request page lists its messages: let it show this one's new state.
                announce(db, EventKind.REQUEST_CHANGED, request_id)
            await db.commit()
        if wait is not None:
            self._later(row_id, wait)
        else:
            await self._wake_next(channel, recipient, row_id)
        logger.info(
            "Outbox: message %s %s",
            row_id,
            type(result).__name__.lower() if wait is None else f"retries in {wait:.0f} s",
            extra={"fields": {"outbox_id": row_id, "attempts": attempts}},
        )

    async def _wake_next(self, channel: Channel, recipient: str, after_id: int) -> None:
        """This row is done: wake the next pending one to the same address, or schedule it."""
        if self._sessions is None:
            return
        async with self._sessions() as db:
            following = (
                await db.execute(
                    select(
                        OutboundMessage.id,
                        func.extract("epoch", OutboundMessage.next_attempt_at - func.now()),
                    )
                    .where(OutboundMessage.channel == channel)
                    .where(OutboundMessage.recipient == recipient)
                    .where(OutboundMessage.state == MessageState.PENDING)
                    .where(OutboundMessage.id > after_id)
                    .order_by(OutboundMessage.id)
                    .limit(1)
                )
            ).first()
            await db.commit()
        if following is None:
            return
        next_id, wait = following
        if wait is not None and float(wait) > 0:
            self._later(next_id, float(wait))
        else:
            self.wake([next_id])

    async def sweep(self) -> None:
        """At startup: expire what is too old, then send (or schedule) what is still pending."""
        if self._sessions is None:
            return
        async with self._sessions() as db:
            expired = await db.execute(
                update(OutboundMessage)
                .where(OutboundMessage.state == MessageState.PENDING)
                .where(OutboundMessage.created_at < func.now() - OUTBOX_MAX_AGE)
                .values(state=MessageState.FAILED, last_error=EXPIRED)
            )
            due = (
                await db.execute(
                    select(
                        OutboundMessage.id,
                        func.extract("epoch", OutboundMessage.next_attempt_at - func.now()),
                    )
                    .where(OutboundMessage.state == MessageState.PENDING)
                    .where(OutboundMessage.channel.in_(list(self._transports)))
                    .order_by(OutboundMessage.id)
                )
            ).all()
            await db.commit()
        for row_id, wait in due:
            if wait is not None and float(wait) > 0:
                self._later(row_id, float(wait))
            elif self.autostart:
                self._spawn(row_id)
            else:
                self.woken.append(row_id)
        logger.info(
            "Outbox: startup sweep expired %d and found %d pending", expired.rowcount, len(due)
        )


sender = Sender()
