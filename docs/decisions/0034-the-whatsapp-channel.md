# 0034. The WhatsApp channel: Meta's Cloud API on the test number, handled inline

- **Status:** Accepted
- **Date:** 2026-12-12
- **Gameplan ref:** D7 / Phase 8.4, 8.6 (gameplan v1.23)

## Context

WhatsApp is how most people in Mumbai message. Meta's Cloud API offers a free test number that
can message up to 5 phones on its list, which fits a demo; nothing is public. Meta posts every
update to one webhook, signed with the Meta app's secret, and retries any delivery that doesn't
get a 200 "with decreasing frequency … for up to 7 days" (WhatsApp webhooks overview). The API
runs on Render's free plan: one instance that sleeps and takes about a minute to wake.

Meta's docs as of 2026-12-12 (read before writing this): Graph API v27.0 is current (introduced
2026-11-04). Since April 2026 every message carries a business-scoped user id (BSUID,
`from_user_id`, e.g. `US.13491208655302741918`); the phone number (`from`) is omitted when the user
has adopted a username, and Meta says to identify and reply to users by the BSUID, in the send
request's `recipient` field (sending to BSUIDs works since July 2026). Edits (`edit`) and deletes
(`revoke`) reach only "Coexistence" numbers, not the test number.

## Decision

**Two routes, off until configured.** `GET /api/v1/channels/whatsapp/webhook` is Meta's
verification: `hub.mode=subscribe` with the right `hub.verify_token` (constant time) gets
`hub.challenge` back as plain text; anything else 403; 10 a minute per IP. `POST` takes the
updates. Both answer 404 unless all four settings are set: `WHATSAPP_ACCESS_TOKEN` (a system
user's token), `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID`.
Production refuses to start with some and not others, naming the missing ones, never a value.
`WHATSAPP_API_BASE` (default `https://graph.facebook.com`) lets tests and the click-through point
at a fake. `GRAPH_API_VERSION = "v27.0"` is pinned in `services/whatsapp.py`.

**The signature, before parsing.** `X-Hub-Signature-256` must be `sha256=` and the HMAC-SHA256 of
the raw request bytes with the app secret, compared in constant time; otherwise 401 and nothing
is stored. The raw bytes, because the same JSON re-serialised has another signature.

**Inline, like Telegram (gameplan v1.23).** The POST answers 200 only once every message in it is
stored and its reply is an outbox row. Meta retries anything else for up to 7 days, and intake is
idempotent on the message id, so a cold start delays a message but never loses it, and a crash
halfway through a POST loses nothing: its retry finds the stored messages as redeliveries. One
POST can carry several entries, changes and messages; each message is handled in turn. Messages
for another phone number id, other fields and status updates about our own messages (sent,
delivered, read, failed, played) get the 200 and are ignored.

**What a message does.** The sender is the BSUID, or the phone number when a payload has none
(`from_user_id or from`; reversed by the amendment below); the external id is the WhatsApp message id (`wamid.…`). A text goes to
intake and gets the acknowledgement with the code and the demo notice; a redelivery sends
nothing; a refused text gets one reply. WhatsApp has no commands, so whole messages are read as
words, in any case: `help` or `start` gets the help; `status` lists the sender's reports;
`status CODE` answers for one. Media, locations, contact cards and other non-text messages get
one reply asking for the need as text, with the place. Reactions, deletes and system notices get
nothing. An edit, if one ever comes, gets Telegram's one answer per edited message. The texts are
Telegram's (`reporter_messages.py`), with the words named the WhatsApp way.

**A per-sender limit.** 10 messages a minute per sender (`WHATSAPP_PER_SENDER_PER_MINUTE`), on the
rate limiter's clock: every update comes from Meta's servers, so per IP would throttle everyone
together. Over it nothing is stored and the sender hears "too many" once a window.

**Sending.** `WhatsAppTransport` posts a text (`preview_url: false`) to
`/{version}/{phone_number_id}/messages`, the token in the `Authorization` header, never in a URL;
a BSUID goes in `recipient`, a phone number in `to`. Meta's answers, by error code:

- accepted (2xx): sent. That means Meta accepted it, not that it was delivered;
- rate limits (4, 80007, 130429, 131056), temporary errors (1, 2, 131000, 131016, 133004), any
  other 429 or 5xx, timeouts and network errors: retry, on the outbox's backoff;
- outside the 24-hour reply window (131047), a recipient not on the test number's list (131030),
  a bad or expired token (0, 190), a missing permission (3, 10, 200–299), a bad parameter (100,
  131008, 131009), undeliverable (131026), a restricted number (131048): refused at once, with a
  plain reason. Neither fixes itself on a retry, and the nightly reset keeps every demo request
  younger than 24 hours, so a status message is normally inside the window;
- any other code: refused, as "WhatsApp refused it (code N)." Meta's own words are never kept:
  they could repeat what was sent, and the reason is shown on the request page.

131030 isn't on Meta's current error-codes page; it is the code the test number answers for a
number not on its list, kept by its meaning.

`whatsapp` joins `REPLY_CHANNELS`, so status messages reach WhatsApp reporters exactly as they
reach Telegram's (ADR 0032).

**Privacy.** The sender (a BSUID or a phone number) is stored only as `inbound_messages.sender` and
`outbound_messages.recipient`, never returned by an API response and never logged; no name or
username is kept. No token, app secret or verify token appears in a log, an error, a stored reason
or a response. Meta sends the verify token in the verification URL's query, and uvicorn's access
log records each path with its query: a filter on that logger (`RedactSecrets` in
`utils/logger.py`) writes `hub.verify_token=<redacted>` instead. The local click-through found it;
the unit tests run without uvicorn's access log, so one now logs as uvicorn does.

## Consequences

- Reporters on WhatsApp get the same acknowledgement, words and status messages as on Telegram,
  through the same intake and outbox.
- Only the 5 phones on the test number's list can use it: there is no public WhatsApp link; the
  demo recording (8.7) shows it.
- A slow pipeline (a cold start) makes Meta wait for its 200 and maybe retry; the retry is a
  redelivery. If speed ever matters, store the raw update first (an inbox) and process it after.
- "Sent" on the request page means Meta accepted the message. Delivery and read receipts arrive
  as status updates and are ignored.
- A reporter whose BSUID changes (a new phone number) is a new sender: their old reports aren't
  in `status`.

## Alternatives considered

- **An immediate 200 with the work in the background (8.4's first plan):** a crash after the 200
  loses a message Meta won't resend.
- **A library (pywa, heyoo):** one endpoint and a dozen fields; httpx is already in use and the
  fake stays simple.
- **The phone number as the sender:** Meta omits it for users with a username; the BSUID is
  always there and isn't a phone number. (Chosen after all: see the amendment.)
- **Recording delivery and read receipts:** another state per message for little value in a demo.

## Amendment (2026-12-12): reply to the phone number

**What the live test showed.** With the four settings on, Krish's WhatsApp reports arrived (in the
queue, with the WhatsApp badge), but every reply failed with 131030, "This number isn't on the
test number's list". That list holds phone numbers, and a reply addressed to a BSUID (in
`recipient`) doesn't match it.

**Decision.** The sender is the phone number (`from`) whenever a message has one, and the BSUID
(`from_user_id`) only when it doesn't (a user with a username and no visible number). Replies
still use `to` for a phone number and `recipient` for a BSUID. `status` looks up the same sender,
so a reporter's `status` finds their reports either way.

**Consequences.**
- `inbound_messages.sender` and `outbound_messages.recipient` now hold a phone number for most
  WhatsApp reporters. The rules are unchanged: never returned by any route, never logged, deleted
  by the nightly reset.
- Rows written before this change hold BSUIDs; the nightly reset clears them, so there is no
  migration. Until then, a reporter's `status` doesn't find a report sent before the change.
- A username-only user is still replied to by BSUID; whether the test number accepts that is
  untested (no such phone on its list).

## Amendment (2026-12-17): not part of the live demo

The channel was built and tested end to end on Meta's test number on 12 December 2026: reports
arrived with the WhatsApp badge, and the acknowledgement and status messages were sent. Meta has
since restricted the test account until a business is verified, so WhatsApp isn't part of the
live demo. The code, the tests and the runbook (docs/deploy.md) stay as they are. The landing
page, the report receipt and the README name the web form and Telegram as the ways to report, and
the landing page's WhatsApp card says it was built and tested on Meta's test number and isn't
open to the public.
