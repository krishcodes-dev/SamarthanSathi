"""
Live updates (gameplan 7.3, ADR 0028): an in-process broker that the dashboard's stream reads.

Routes call `announce(db, kind, id)` before they commit. The events wait on the session and are
published only after the commit succeeds (a rollback drops them), so a client never refetches a
change that didn't happen. An event is a kind and an id, nothing else: no message text and no
contact details go out on the stream; the client refetches through the normal routes.

One API instance runs (ADR 0022), so publishing inside the process reaches every open stream.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

logger = logging.getLogger(__name__)

# A comment line this often keeps proxies from closing an idle stream: Render and Cloudflare drop
# a connection after about 100 s without bytes, and some proxies after 30 s.
HEARTBEAT_SECONDS = 25.0
# Open streams in total; one more gets 503. Each is a coroutine and a small queue (all 100 open
# added 5 MiB in the docker job's stream_load.sh, gated under 420 MiB); the demo has a handful of
# dispatchers, so this only stops a script from opening thousands.
MAX_STREAMS = 100
# Events waiting for one slow client. Each only triggers a refetch, so dropping past this loses
# nothing the next event or refetch won't show.
QUEUE_SIZE = 100

_PENDING = "live_events"  # the session.info key for events waiting on the commit


class EventKind(StrEnum):
    REQUEST_CREATED = "request_created"
    REQUEST_CHANGED = "request_changed"
    RESOURCE_CHANGED = "resource_changed"


@dataclass(frozen=True)
class LiveEvent:
    kind: EventKind
    id: uuid.UUID

    def to_sse(self) -> str:
        """One Server-Sent Event: a single data line, then the blank line that ends it."""
        return f"data: {json.dumps({'kind': self.kind.value, 'id': str(self.id)})}\n\n"


class TooManyStreams(Exception):
    """MAX_STREAMS are open: a 503."""


class Broker:
    """Fans events out to every subscriber's queue. Used from the event loop only."""

    def __init__(self, max_streams: int = MAX_STREAMS) -> None:
        self.max_streams = max_streams
        self._queues: set[asyncio.Queue[LiveEvent]] = set()

    @property
    def open_streams(self) -> int:
        return len(self._queues)

    def subscribe(self) -> asyncio.Queue[LiveEvent]:
        if len(self._queues) >= self.max_streams:
            raise TooManyStreams
        queue: asyncio.Queue[LiveEvent] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[LiveEvent]) -> None:
        self._queues.discard(queue)

    def publish(self, live_event: LiveEvent) -> None:
        for queue in self._queues:
            try:
                queue.put_nowait(live_event)
            except asyncio.QueueFull:
                logger.warning("A live stream is %d events behind; dropping one", QUEUE_SIZE)


broker = Broker()


def announce(db: AsyncSession, kind: EventKind, entity_id: uuid.UUID) -> None:
    """Publish this event once the session's transaction commits; never if it rolls back. Call
    it after the route's first query: a rollback with no transaction open does nothing, so an
    event announced then would wait for a later commit."""
    if not db.in_transaction():
        raise RuntimeError("announce() belongs inside the transaction it describes")
    db.sync_session.info.setdefault(_PENDING, []).append(LiveEvent(kind, entity_id))


@event.listens_for(Session, "after_commit")
def _publish_after_commit(session: Session) -> None:
    for live_event in dict.fromkeys(session.info.pop(_PENDING, [])):  # each once, in order
        broker.publish(live_event)


@event.listens_for(Session, "after_soft_rollback")
def _drop_after_rollback(session: Session, previous_transaction: SessionTransaction) -> None:
    # Any rollback of the session's transaction, even one that is a savepoint underneath (the
    # tests run that way); a nested savepoint rolling back leaves the outer events alone.
    if not previous_transaction.nested:
        session.info.pop(_PENDING, None)


async def event_stream(
    queue: asyncio.Queue[LiveEvent],
    expires_at: datetime,
    now: Callable[[], datetime],
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """The stream's body: events as they come, a heartbeat comment when idle, and the end when
    the access token expires (the client refreshes and reconnects). Unsubscribes however it ends,
    a client disconnecting included."""
    try:
        yield ": connected\n\n"
        while (left := (expires_at - now()).total_seconds()) > 0:
            try:
                live_event = await asyncio.wait_for(queue.get(), timeout=min(heartbeat, left))
            except TimeoutError:
                if (expires_at - now()).total_seconds() > 0:
                    yield ": heartbeat\n\n"
                continue
            yield live_event.to_sse()
    finally:
        broker.unsubscribe(queue)
