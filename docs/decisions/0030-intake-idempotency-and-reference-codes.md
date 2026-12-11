# 0030. Intake: one service, idempotent on the message, with reference codes

- **Status:** Accepted
- **Date:** 2026-12-11
- **Gameplan ref:** D7 / Phase 8.1, 8.2 (ADR 0007)

## Context

Phase 8 adds Telegram (8B) and WhatsApp (8C) beside the web form. Webhooks retry: Telegram
redelivers an update until it gets a 200, and WhatsApp may deliver one message more than once,
sometimes at the same moment. The web form has the same problem in a smaller form: the free API
takes about a minute to wake, the form's request can time out meanwhile, and a reporter who presses
Submit again used to create a second request.

Until now a reporter also had no way to find out what happened to their report: the request id is
a UUID they never see, and every read of a request needs a dispatcher's account.

## Decision

**One intake service.** `services/intake.py → intake(db, InboundText)` takes a channel (`web`,
`telegram`, `whatsapp`), the channel's message id, the sender (null for the web), the text and,
for the web, the reporter's corrections. It runs the existing pipeline unchanged and returns the
request and whether this call created it. Channel adapters only translate: submit is the web one;
8B and 8C add theirs and call the same function.

**Idempotent on (channel, external id).** A table `inbound_messages` (channel, external id,
sender, the request, received at; no message text, the request holds it) is unique on
(channel, external_id). The service:

1. reads whether this message was already taken; if so, it returns that request without running
   the pipeline (the same id with a different text is a `MessageConflict`, a 409 on the web);
2. otherwise ends that read's transaction (a commit, so no transaction is open while the pipeline
   runs for up to seconds), runs the pipeline in a worker thread;
3. in one transaction, inserts the request, then claims the message with
   `INSERT … ON CONFLICT DO NOTHING RETURNING id`. If a concurrent delivery of the same message is
   in flight, Postgres makes this insert wait for that transaction: if it commits, nothing is
   inserted, so this call rolls back its request and returns the winner's; if it rolls back, this
   call claims the message.

The request and its message row commit together, so a delivery that fails partway leaves nothing
behind and its retry creates the request; there is never a message row without its request.

**The web form's message id.** Submit takes an optional `client_message_id` (a UUID). The form
makes one per message it sends: the same text and corrections again (a retry) reuse it, a change
to either gets a new one, and a stored report clears it. 201 means this call created the request;
200, with the same body, means the id was already taken. Without an id the server makes one, so a
caller that doesn't send one gets today's behaviour: every call creates a request.

**Reference codes.** Every request gets a code: 8 characters of Crockford base32 (digits and
letters without I, L, O and U), drawn with `secrets`, stored and shown as `XXXX-XXXX`, unique in
the database with a CHECK on the format. 32^8 is about 1.1 × 10^12; with the public lookup limited
to 30 a minute per IP, finding any one of a thousand stored codes takes one address about 70 years
of guessing on average. A code that is already taken is drawn again, at most 5 times. Input is
read generously: any case, with or without the dash, I and L as 1, O as 0.

**The public status lookup.** `GET /status/{code}` returns the code, the status, when the status
last changed and whether the report was merged, and nothing else. A duplicate shows the status of
the request it repeats, without that request's code (it is another reporter's). An unknown or
malformed code gets one generic 404. Dispatchers find the whole request with
`GET /requests/by-code/{code}`.

## Consequences

- 8B and 8C add an adapter each: verify the webhook, build an `InboundText`, call `intake`, reply
  with the code. Retries and concurrent deliveries are already handled and tested.
- Migration 0008 backfills every existing request with channel `web` and a fresh code, so both
  columns are NOT NULL.
- A redelivery is recognised by its id and checked against its text only. The same web id with
  the same text but other corrections returns the first request; the form never does that.
- The code's free-check is a read before the insert. Two requests drawing the same new code in the
  same instant would both pass it and the second insert would fail with a 500 (its retry
  succeeds). At about 1 in 10^12 per pair this is left; a savepoint around the insert would close
  it.
- `inbound_messages.sender` holds a phone number or a chat id once 8B and 8C exist: personal data,
  covered by `docs/privacy.md` and emptied by the nightly reset.
- uvicorn's access log records request paths, so codes looked up appear in the API's logs. A code
  reveals only a status.

## Alternatives considered

- **An advisory lock per message, or `SERIALIZABLE`:** both work, but the unique index already
  expresses the rule, and `ON CONFLICT DO NOTHING` needs no retry loop.
- **Running the pipeline inside the transaction:** simpler ordering, but it holds a connection
  and a transaction open during spaCy and geocoding, and a redelivery would wait on it.
- **An `Idempotency-Key` header** instead of a body field: the same idea, but the message id is
  part of what the channels send in their bodies (Telegram's `update_id`, WhatsApp's message id),
  so the web form does the same.
- **The request's UUID, or a short sequential number, as the reporter's code:** a UUID is too long
  to read out on a phone; a sequence is guessable and leaks the volume of reports.
- **Shorter codes (6 characters, about 10^9):** easier to read, but guessable within months by one
  address at the lookup's rate.
