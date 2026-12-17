# 0032. Outbound messages: an outbox table, sent after the commit by an in-process sender

- **Status:** Accepted
- **Date:** 2026-12-12
- **Gameplan ref:** D7 / Phase 8.5

## Context

From 8B the API answers reporters on their own channel: an acknowledgement with the reference
code, a reply to a command, and a message when the request's status changes. Sending inside the
request's transaction is wrong both ways: a send followed by a rollback tells the reporter about a
change that never happened, and a commit followed by a crash loses the message. Telegram also
retries webhooks that answer slowly, so the webhook can't wait for `sendMessage`. Render's free
plan runs one instance that sleeps; there is no worker process and no cron.

## Decision

**A table, written in the change's transaction.** `outbound_messages` (migration 0009): channel,
recipient, request (nullable: a reply to a command has none), kind, text, a unique `key`, state
(`pending`, `sent`, `failed`), attempts, `next_attempt_at`, the last error, created and sent
times. `services/outbox.py → enqueue` inserts with `ON CONFLICT (key) DO NOTHING`, so a message
can only exist once:

- `ack:<request>`: the acknowledgement;
- `status:<request>:<status>`: a status message;
- `reply:telegram:<chat>:<message>` (`limit:…` for the one "too many" reply, `edit:…` for the
  answer to an edited message): a reply.

**Status messages come from the audit row.** Every status change, manual or automatic, writes a
`status_changed` audit event (ADR 0025). An `after_flush` listener turns each new one into a
message when the request came in on a channel that can be answered (Telegram), with the
recipient read from its `inbound_messages` row in the same statement. No route calls the outbox
for a status, so no path can forget to. `in_progress`, `fulfilled`, `cancelled` and `duplicate`
send one; `new` and `closed` don't. The text never holds a dispatcher's reason or note.

**Sent after the commit, in process.** The session remembers the new rows; `after_commit` hands
their ids to `outbox.sender`, `after_soft_rollback` drops them. The sender runs each send as an
`asyncio` task, so the webhook's 200 never waits for Telegram.

**A claim before every send.** One `UPDATE … WHERE id = :id AND state = 'pending' AND
next_attempt_at <= now()` takes the row, adds an attempt and pushes `next_attempt_at` 2 minutes
ahead (a lease), and commits. Only the winner sends, so two instances, or a startup sweep racing
a fresh wake-up, can't both send it. A sender that dies mid-send leaves the row to be retried
after the lease.

**Retries.** A timeout, a network error or a 5xx retries after 10 s, 1 min, 5 min, 30 min, then
fails after 5 attempts (`OUTBOX_MAX_ATTEMPTS`). A 429 waits Telegram's `retry_after`. A 403 (the
reporter blocked the bot), a missing chat or any other 400 fails at once. Retries are
`loop.call_later` timers; nothing polls the table.

**At startup**, in the background: rows pending for more than 24 hours (`OUTBOX_MAX_AGE`) are
marked failed ("Not sent within 24 hours"), and the rest are sent or rescheduled. The nightly
reset empties the table.

## Consequences

- A message exists exactly when its change commits, and is sent at most once per claim.
- A restart loses only the timers; the startup sweep picks the rows up again. A row whose
  instance sleeps waits until the next wake-up (at most a day, then it expires).
- The dispatcher sees each message's state on the request page (`GET /requests/{id}/messages`),
  and a send announces a `request_changed` event so an open page updates.
- `next_attempt_at` is one more column than the gameplan's list: it carries both the retry time
  and the claim lease.
- WhatsApp (8C) adds a transport and adds its channel to `REPLY_CHANNELS`; nothing else changes.

## Note (2026-12-17): one at a time per recipient

A dispatch that meets the need writes "Help is on the way" and "The help asked for has been sent"
together, and a task per row could deliver them reversed. Messages to one recipient on one channel
now go out one at a time, in id order: a row can't be claimed while an earlier one to the same
address is pending, retries included, and when a row is sent or fails for good the sender wakes
the next. The claim checks this in the database, so it holds for the startup sweep and for two
instances during a deploy. Different recipients still send in parallel. The cost: a message
retrying for an outage holds the later ones to that reporter until it is sent or gives up.

A delivery that stops being handled must not strand the messages behind it. A send that raises
something the transport didn't map counts as a retry, so OUTBOX_MAX_ATTEMPTS still ends it. Any
other failure in a delivery (the database, mid-way) tries the row again after the claim's lease.
A pending row that can't be claimed checks again when it is due, or after a lease, so a lost
wake-up only delays it; with nothing pending, no timer runs. Accepted: if the database fails after
a send but before its outcome is saved, that message is sent again once the lease is over.

## Alternatives considered

- **Send inline, in the route:** a rollback after a send, or a slow Telegram holding the
  webhook past its retry. Refused.
- **A worker process or a queue (Redis, a cron that polls):** not on the free plan, and more
  moving parts than one instance needs.
- **Status messages called from each route:** six call sites (dispatch, the manual changes, the
  quantity correction) that each have to remember; the audit row already exists for every one.
