# Privacy

What the system stores about the people who report a need, who can see it, and how long it is
kept. Accurate as of Phase 9, with the web form, Telegram and WhatsApp.

## What's stored

| Where | What | Personal data |
|---|---|---|
| `crisis_requests` | the message as sent (`raw_text`), the extraction (need, place, quantity, the phone number found, as `contact`), the urgency analysis, the status and its reason, the reference code, the channel | the message may hold a name, an address and a phone number |
| `inbound_messages` | the channel, the channel's message id, the sender, the request, when it arrived | the sender: none for the web form; a Telegram chat id (a number; never a name, username or phone number from Telegram); for WhatsApp, the phone number (or Meta's business-scoped user id when a message has none, for a user with a username and no visible number; never the profile name). Never the text |
| `outbound_messages` | each message sent to a reporter: channel, recipient, the request (if any), kind, the text, its state, attempts and last error | the recipient (the Telegram chat id, or the WhatsApp phone number or user id); the text holds only the reference code and fixed sentences, never a reason a dispatcher typed |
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

## Telegram

Messages to and from the bot pass through Telegram's servers and stay in the chat on the
reporter's phone and on Telegram's side; the nightly reset can't delete them. The API stores only
the chat id, to answer and to list a chat's reports for `/status`. It is never returned by an API
response: the request page shows what each message was and whether it was sent, not to whom. A
reporter who blocks the bot gets no more messages (the send fails and isn't retried).

## WhatsApp

Messages to and from the WhatsApp test number pass through Meta's servers. What Meta keeps (the
messages, the phone number, delivery data) is under Meta's terms and outside the app's control;
the nightly reset can't delete it. The API stores only the sender's identifier: for most
WhatsApp reporters their **phone number**, since the test number accepts replies only to the phone
numbers on its list (ADR 0034, amendment); Meta's business-scoped user id (a code like `IN.1349…`)
only when a message has no number. It is stored as `inbound_messages.sender` and
`outbound_messages.recipient`, to reply and to answer `status`, and deleted by the nightly reset.
It is never returned in a response (not even masked) and never logged; the profile name Meta sends
is not kept. Only the 5 phones on the test number's list could reach it, and Meta has since
restricted the test account until a business is verified, so WhatsApp isn't part of the live
demo (it was tested end to end on 12 December 2026).

## Map tiles (Stadia Maps)

The dispatcher's maps (the queue map and a request's small map, Phase 9C, ADR 0038) load their
background tiles from Stadia Maps (`tiles.stadiamaps.com`), directly from the dispatcher's
browser. Only signed-in staff see a map: a reporter's browser never loads a tile.

- What Stadia receives with each tile request: the viewer's IP address, the browser's usual headers
  and our origin (`https://samarthansathi.krishcodes.dev/`). The tile layer sends
  `Referrer-Policy: strict-origin` (every other request sends no referrer), so no path, request id
  or other app data reaches Stadia. The tile coordinates show which part of Mumbai is on screen.
- Cookies: none. Stadia's privacy policy says "end users of applications built with our services
  never receive cookies from Stadia Maps" (https://stadiamaps.com/privacy-policy/, effective
  9 November 2026).
- Logs: the same policy lists server logs as kept for "approximately 7-14 days".

## Phone numbers are masked by the API

ADR 0031. Every response that returns a stored request shows each phone number with all but its
last 2 digits replaced by `•`, in the message and in the extracted contact, place and count of people
(the extraction can copy a number into either). Text staff type is
masked the same way: a status reason, dispatch notes, and the reasons in the timelines and the
audit log, and the place in a request's name there. Names of resources and providers are shown as typed. It happens in the
API's response schemas, so the dashboard, DevTools and a direct API call all get the same masked
value. Storage keeps the real number. There is no reveal in the demo: its passwords are public.

## Retention

The demo deletes everything once a day: `reset_demo.py`, run by `.github/workflows/demo-reset.yml`,
scheduled for 02:47 IST (from 10 to 16 December 2026 GitHub started it 11 to 18 hours late; docs/deploy.md §8), empties every table the app writes (requests, inbound and outbound messages,
corrections, feedback, dispatches, audit events, sessions) and seeds the demo resources and
accounts again, then adds six invented sample reports (ADR 0039). A report lives at most about a day in the tables. Neon's own restore history (its plan's history
window) is outside the app's control and not covered here.

## What's never logged

The API logs one JSON line per event on stdout (Render keeps them). It never logs a message's
text, a phone number, a sender (a chat id), a place as typed, the bot's token or a password; a
database error is logged without the values it was given. `request_processed`
has only the request id, the channel, the need type, the urgency level and the message's length;
tests check that a submitted number and the bot's token never reach the logs. Two things do appear: uvicorn's access log records each request's
path and the address it received the request from (with Meta's verify token blanked to
`<redacted>` in the WhatsApp verification's query), so a reference code looked up
(`/status/{code}`, `/requests/by-code/{code}`) is in it; a code reveals only a status.
