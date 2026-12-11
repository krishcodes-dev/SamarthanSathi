# Privacy

What the system stores about the people who report a need, who can see it, and how long it is
kept. Accurate as of Phase 8A; 8B (Telegram) and 8C (WhatsApp) extend it.

## What's stored

| Where | What | Personal data |
|---|---|---|
| `crisis_requests` | the message as sent (`raw_text`), the extraction (need, place, quantity, the phone number found, as `contact`), the urgency analysis, the status and its reason, the reference code, the channel | the message may hold a name, an address and a phone number |
| `inbound_messages` | the channel, the channel's message id, the sender, the request, when it arrived | the sender: none for the web form; a Telegram chat id or a WhatsApp number from 8B and 8C. Never the text |
| `reporter_corrections` | the reporter's corrections and the original extraction | as the request |
| `feedback_user` | whether the reporter confirmed the preview | none |
| `audit_events` | who changed what: dispatches, status changes, quantity corrections, resource and provider edits | the dispatcher's user id; a reason a dispatcher typed. Never a message's text |
| `users`, `refresh_tokens` | staff accounts: email, an argon2id hash of the password, hashes of refresh tokens | staff emails |

No account is needed to report a need or to check on one, and the web form stores no sender.

## Who sees what

| Who | Sees |
|---|---|
| Anyone (no account) | Preview: their own message's analysis, unmasked (nothing is stored). After submitting: their own request, with phone numbers masked, and its reference code. The status lookup: for a code, only its status, when it changed and whether it was merged; never the text, place, need or a phone number, and never another report's code |
| Dispatcher, admin | Every request, with phone numbers masked; the queue, matches, dispatch history and timelines. Admins also the audit log, which names requests by need and place only |

## Phone numbers are masked by the API

ADR 0031. Every response that returns a stored request shows each phone number with all but its
last 2 digits replaced by `•`, in the message and in the extracted contact. Text staff type is
masked the same way: a status reason, dispatch notes, and the reasons in the timelines and the
audit log. Names of resources and providers are shown as typed. It happens in the
API's response schemas, so the dashboard, DevTools and a direct API call all get the same masked
value. Storage keeps the real number. There is no reveal in the demo: its passwords are public.

## Retention

The demo deletes everything every night: `reset_demo.py`, run by `.github/workflows/demo-reset.yml`
at 02:47 IST, empties every table the app writes (requests, inbound messages, corrections,
feedback, dispatches, audit events, sessions) and seeds the demo resources and accounts again. A
report lives at most about a day in the tables. Neon's own restore history (its plan's history
window) is outside the app's control and not covered here.

## What's never logged

The API logs one JSON line per event on stdout (Render keeps them). It never logs a message's
text, a phone number, a sender or a password. `request_processed` has only the request id, the
channel, the need type, the urgency level and the message's length; tests check that a submitted
number never reaches the logs. Two things do appear: uvicorn's access log records each request's
path and the address it received the request from, so a reference code looked up
(`/status/{code}`, `/requests/by-code/{code}`) is in it; a code reveals only a status.
