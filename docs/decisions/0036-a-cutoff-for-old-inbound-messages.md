# 0036. A cutoff for old inbound messages

- **Status:** Accepted
- **Date:** 2026-12-12
- **Gameplan ref:** Phase 9, 9.5 (session 9A, review question Q1)

## Context

Intake is idempotent on the message id (ADR 0030), so a replayed Telegram update or WhatsApp
message is a redelivery: nothing stored or sent twice. But the nightly reset (gameplan 5.3)
empties `inbound_messages`, and with it the memory of which ids were seen. Someone holding a
captured body (Meta's signature stays valid on the same bytes) or Telegram's secret header could
replay an old message after a reset and create its report again, with a reply to the original
sender.

Genuine deliveries are never old: Meta retries a failed webhook for at most 7 days, and Telegram
keeps an undelivered update for 24 hours.

## Decision

- An inbound message sent more than 7 days ago (`MAX_INBOUND_AGE`, `services/conversation.py`) is
  ignored: the webhook answers 200, nothing is stored, no reply is queued, and the log line names
  only the channel.
- The time is WhatsApp's `timestamp`, and Telegram's `edit_date`, or `date` when there is no
  `edit_date` (so a recent edit of an old message still gets its answer).
- A message without a readable time is handled as before.
- The check comes before the per-sender limit, so an old message doesn't count toward it.

## Consequences

- A replay older than 7 days does nothing, whatever the reset has emptied.
- The window that remains: a replay within 7 days after a nightly reset still creates the report
  again. Full protection would need a record of message ids that outlives the reset (a table the
  reset keeps, or ids kept for 7 days); not worth it for a demo whose data is wiped nightly.
- Telegram's secret header works like a password: anyone holding it can forge updates, from any
  chat and with any date, which no cutoff stops. If it ever leaked, Krish would rotate it (a new
  `TELEGRAM_WEBHOOK_SECRET` in Render, registered with `setWebhook`). That is the owner's step.
- A server clock wrong by days would drop or admit messages at the edge; Render's clock is synced.

## Alternatives considered

- **A table of seen message ids that the reset keeps:** full protection, but a table outside the
  reset's "everything" holds sender-linked ids past the nightly wipe, against docs/privacy.md.
- **A shorter window (24 hours, Telegram's own):** would drop a genuine WhatsApp retry after a
  long outage; 7 days is the longest genuine delivery on either channel.
