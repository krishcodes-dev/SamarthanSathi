# 0028. Live updates: in-process pub/sub over Server-Sent Events

- **Status:** Accepted
- **Date:** 2026-12-11
- **Gameplan ref:** O2 / Phase 7.3

## Context

Two dispatchers working the queue at once should each see the other's changes without reloading.
Until now a page refetched only when its tab became visible again (no timer: a polling tab would
keep the free API, and with it Neon, awake). Gameplan O2 left open how updates fan out: inside the
process, or through PostgreSQL `LISTEN/NOTIFY`.

The API runs as exactly one instance on Render Free (ADR 0022); migrations at startup and the
in-process rate limits (ADR 0023) already depend on that.

## Decision

**Fan-out inside the process.** `app/services/live.py` holds a `Broker`: a set of bounded
`asyncio.Queue`s, one per open stream. With one instance, publishing to every queue reaches every
connected dashboard.

**Only after the commit.** A route calls `announce(db, kind, id)` inside its transaction. The event
waits in `session.info` and a SQLAlchemy `after_commit` hook publishes it; a rollback
(`after_soft_rollback` on the session's own transaction) drops it, so a client never refetches a
change that didn't happen. `announce` refuses to run outside a transaction, where a rollback would
do nothing and the event would leak into a later commit. Writes that announce: submit
(`request_created`), dispatch (`request_changed` and `resource_changed`), status changes and
quantity corrections (`request_changed`), and every resource write: create, edit, stock, archive,
restore (`resource_changed`).

**Events carry a kind and an id, nothing else.** No message text and no contact details go out on
the stream: the client refetches through the ordinary routes, which apply the same policies.

**The stream.** `GET /api/v1/stream`, dispatcher policy, `text/event-stream` with
`Cache-Control: no-cache` and `X-Accel-Buffering: no`. One `data:` line per event, a `: heartbeat`
comment after 25 s of silence (`HEARTBEAT_SECONDS`; proxies drop idle connections at 30–100 s),
and at most `MAX_STREAMS` (100) open at once; one more gets 503. The access token goes in the
`Authorization` header, never the URL, because uvicorn's access log records paths with their query
strings. So the browser reads the stream with `fetch` and a stream reader, not `EventSource`
(which can't send headers), and a parser of about 30 lines (`frontend/src/api/sse.ts`).

**Token expiry ends the stream.** The token is checked once, when the stream opens; the server
closes the stream when that token expires (at most 15 minutes), so a revoked or downgraded account
doesn't keep receiving events. The client then refreshes through the shared refresh and reconnects.

**The client** (`frontend/src/utils/useLiveEvents.ts`) closes the stream when its tab is hidden and
reopens it, with one refetch, when the tab is visible again: a forgotten tab must not keep the free
server awake. After a drop it reconnects with capped exponential backoff and jitter. The dashboard
refetches the queue at most once every 2 s however many events arrive, through the same
`fetchQueue` as the tab-return refetch, so a card kept for its feedback form stays. The detail page
refetches its request when an event names it.

## Consequences

- One more open connection per dashboard tab while it is visible. Each costs a coroutine and a
  queue of at most `QUEUE_SIZE` (100) small events; a client that falls that far behind loses
  events, which is harmless because the next event or refetch shows the current state.
- An open stream counts as activity to Render, so a *visible* dashboard keeps the API awake, as a
  person using it would. A hidden one doesn't: it closes its stream.
- **The nightly reset** changes the database from outside the app (a GitHub Actions job running
  `reset_demo.py` against Neon). The API publishes nothing for it, so an open dashboard keeps
  showing the old cards until its next refetch: the next event, a reconnect, or the tab becoming
  visible again. The streams themselves are unaffected (the reset doesn't touch the API process).
  At 02:47 IST nobody is expected to be watching, and the next morning's first visible tab
  refetches.
- Any other out-of-process write (a script, `psql`) is invisible to the stream in the same way.
- **More than one instance** would break this: each process would only reach its own streams. The
  path then is PostgreSQL `LISTEN/NOTIFY`: publish with `NOTIFY` in the same transaction (Postgres
  delivers it only on commit) and have each instance `LISTEN` on one long-lived connection. That
  needs a direct, non-pooled Neon connection, which the app already uses.

## Alternatives considered

- **`LISTEN/NOTIFY` now:** correct for many instances, but with one instance it adds a long-lived
  database connection that would keep Neon awake while the API is up, and reconnect handling for
  it, for no gain.
- **`EventSource`:** reconnects by itself, but can't send an `Authorization` header; the token would
  have to go in the URL (logged) or a cookie (the refresh cookie is scoped to `/auth`, ADR 0027).
- **WebSockets:** two-way, which the dashboard doesn't need, and a second protocol through the
  proxies.
- **Polling on a timer:** keeps the free API and Neon awake for as long as a tab is open.
- **Events carrying the changed row:** saves a refetch, but would put message text and phone
  numbers on a second channel with its own access rules to get right.

## Amendment (Phase 7C, 2026-12-11): streams end when an instance stops

Measured locally in Phase 7C: on SIGTERM, uvicorn closes its listener but by default waits for
every open connection to end, and a stream never ends by itself (until its token expires). A
stopping instance therefore keeps serving its streams for as long as the platform lets it live.

On Render, a deploy goes like this: the new instance starts and passes its health check, traffic
moves to it, the old instance is kept for 60 s, then gets SIGTERM and is killed 30 s later. New
requests already go to the new instance; the streams opened before stay on the old one, which never
hears the new instance's events.

The Dockerfile now starts uvicorn with `--timeout-graceful-shutdown 5`. By the time SIGTERM comes,
only streams are left on the old instance, and 5 s is ample for any other request to finish. After
those 5 s uvicorn cancels the streams and exits; each dashboard reconnects (to the new instance) and
refetches on open, so nothing stays missed.

Consequences:

- During a deploy, dashboards whose stream is on the old instance miss the new instance's events for
  up to about 65 s (the 60 s overlap plus the grace), then reconnect and refetch. Without the flag it
  would be up to about 90 s, until Render's kill.
- CI's docker job opens a stream, runs `docker stop` and checks that the container exits on its own
  within the grace plus 3 s (not docker's SIGKILL, exit code 137) and that the stream ended
  (`scripts/stop_with_stream.sh`). Locally: 6.3 s, exit code 0.
- uvicorn logs each cancelled stream as an ERROR with a traceback ("timeout graceful shutdown
  exceeded"): one per open stream at each deploy. Accepted as noise; ending streams before the
  cancel would need a shutdown signal inside the stream, which isn't worth it for one instance.
