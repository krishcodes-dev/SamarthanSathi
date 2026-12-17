# API

Accurate to the current code. Later phases update this file when the contract changes.

- Base URL (local): `http://localhost:8000`. Business routes are under `/api/v1`.
- Database: PostgreSQL (see `docs/architecture.md`).
- Auth (ADR 0027): every route has one policy, in the **Policy** column below. **public**: anyone.
  **dispatcher**: a dispatcher or an admin, with `Authorization: Bearer <access token>`.
  **admin**: an admin only. No token, or an expired or invalid one: `401 {"detail": …}` with
  `WWW-Authenticate: Bearer`. The wrong role: `403 {"detail": "This needs the admin role"}`.
  See "Auth" below.
- Content type: JSON, except `GET /api/v1/stream` (`text/event-stream`, see "Live updates").
  FastAPI's interactive docs are at `/docs` and `/redoc`.
- Headers on every response (gameplan 7.4), errors and the 500 included:
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Strict-Transport-Security: max-age=31536000`, `X-Frame-Options: DENY`,
  `Cross-Origin-Resource-Policy: same-site`.
- CORS: only the origins in `CORS_ORIGINS` (production: `https://samarthansathi.krishcodes.dev`),
  with credentials, methods `GET`, `POST`, `PATCH` and request headers `Authorization`,
  `Content-Type`. Any other origin, a Vercel preview included, never gets
  `Access-Control-Allow-Origin` (so browsers refuse it), and its preflight gets `400`.
- Errors (ADR 0014): every error the app raises is `{"detail": "<message>"}` with a string message.
  422 keeps FastAPI's standard shape, `{"detail": [{"loc", "msg", "type", ...}]}`. An unexpected
  error is always `500 {"detail": "Internal server error"}`; the traceback is logged, never sent.
  A 2xx always means the action happened.
- Request bodies (ADR 0035): every body refuses a field it doesn't define and any text holding a
  control character (C0 or DEL; tab and line breaks are fine) with a 422. A body over 128 KiB (3 MiB
  on the WhatsApp webhook) gets `413 {"detail": "Request body too large: …"}`, before it is read
  when its Content-Length says so.
- Phone numbers (ADR 0031): every response that returns a stored request (`CrisisRequestResponse`,
  `CrisisRequestQueueItem`) masks them in `raw_text` and in `extraction.contact`, `.location` and
  `.affected_count` (the extraction can copy a number into the place or the count): each digit but the
  last 2 becomes `•` (`+91 98765 43210` → `+•• ••••• •••10`). Text staff type is masked the
  same way wherever it's returned: `status_reason`, dispatch `notes` (`DispatchResponse`,
  `DispatchLogItem`, `ResourceDispatchItem`), and the `reason` and `notes` values inside an audit
  event's `changes` (the ids beside them are untouched). Names of resources and providers are
  returned as typed, but a request's label (the audit log, a resource's dispatches) masks its place. Preview isn't masked: it stores nothing and echoes the caller's own text.
  There is no route that reveals a number.
- Rate limits (ADR 0023): per client IP per minute, preview 30, submit 10, dispatch 30, status
  changes 30, quantity corrections 30, stock changes 30, 20 for the provider and resource forms
  together (create, rename, edit, archive, restore), and 10 for the two feedback routes together.
  Login: 10 per IP, and 10 failed logins per email (ignoring case; the two demo accounts are exempt); refresh: 30 per IP; logout: 10 per IP. `GET /health`: 30 per IP (it queries the database); `/health/live` and `/` are not limited (no database). The public status lookup: 30 per IP, unknown codes included. Over the limit: `429 {"detail": "Too many requests: …"}` with a
  `Retry-After` header in seconds. Read routes are not limited.

Handlers are named as `file → function`, relative to `backend/app/`.

## Routes

| Method | Path | Policy | Handler | Request | Response | Status codes | Notes |
|---|---|---|---|---|---|---|---|
| GET | `/` | public | `main.py → root` | — | `{message, docs, health}` | 200 | — |
| GET | `/health` | public | `api/health.py → health_check` | — | `{status: "healthy", dependencies: {spacy: "loaded", database: "connected"}}` | 200, 429, 503 | Checks that the spaCy model is loaded and the database answers `SELECT 1`. 503 body: `{"detail": "Unhealthy: spacy, database"}` (only the failing ones; the cause is logged, not returned) |
| GET | `/health/live` | public | `api/health.py → liveness` | — | `{status: "alive"}` | 200 | Render's health check (ADR 0022 amendment): no database call, so its probe every few seconds doesn't keep Neon awake. Not in the OpenAPI schema, not rate-limited |
| POST | `/api/v1/auth/login` | public | `api/routes/auth.py → login` | `LoginRequest` | `TokenResponse`; sets the refresh cookie | 200, 401, 403, 422, 429 | 401 "Wrong email or password" for both a wrong password and an unknown email (one argon2 verify either way). 403 for a disabled account (only with the right password) |
| POST | `/api/v1/auth/refresh` | public (cookie + Origin) | `api/routes/auth.py → refresh` | the refresh cookie | `TokenResponse`; sets a new refresh cookie | 200, 204, 401, 403, 429 | Rotates the token. 204 with no body when no cookie was sent at all: not signed in (every page asks on load, so a signed-out visitor's browser logs no error). 401 (and clears the cookie) for an unknown, expired or revoked token, a disabled user, or a token that was rotated more than 30 s ago (`REFRESH_REUSE_GRACE`), which also revokes its whole family. Within those 30 s a rotated token gets a new pair in the same family (two tabs sending one cookie). 403 when `Origin` isn't in `CORS_ORIGINS` |
| POST | `/api/v1/auth/logout` | public (cookie + Origin) | `api/routes/auth.py → logout` | the refresh cookie | — | 204, 403 | Revokes the cookie's family and clears the cookie; 204 even with no cookie. 403 when `Origin` isn't in `CORS_ORIGINS` |
| GET | `/api/v1/stream` | dispatcher | `api/routes/stream.py → stream` | — | `text/event-stream` | 200, 401, 403, 503 | Live updates; see "Live updates". 503 when `MAX_STREAMS` (100) are open |
| GET | `/api/v1/auth/me` | dispatcher | `api/routes/auth.py → me` | — | `UserInfo` | 200, 401 | 401 also when the user no longer exists or is disabled |
| POST | `/api/v1/requests/preview` | public | `api/routes/preview.py → preview_crisis_request` | `CrisisMessage` | `RequestPreviewResponse` | 200, 400, 422, 429 | Runs the pipeline in a worker thread; stores nothing |
| POST | `/api/v1/requests/submit` | public | `api/routes/requests.py → submit_crisis_request` | `CrisisRequestCreate` | `CrisisRequestResponse` | 201, 200, 400, 409, 422, 429 | The web channel's intake (`services/intake.py`, ADR 0030). 201: this call created the request, with a new `reference_code`. 200, same body: this `client_message_id` was already taken (the pipeline doesn't run again). 409: the same `client_message_id` with another `raw_text`. The pipeline runs again, then the reporter's `corrections` (if any) are applied: the stored extraction, urgency and indexed columns hold the corrected values, and `reporter_corrections` keeps the originals (ADR 0017). 422 for an invalid correction or a `client_message_id` that isn't a UUID. Phone numbers masked |
| GET | `/api/v1/requests/queue` | dispatcher | `api/routes/requests.py → get_crisis_queue` | query `status_filter` (RequestStatus, optional), `limit` (1–200, default 50) | `CrisisRequestQueueItem[]` | 200, 422 | Sorted by `urgency_score` desc, then `created_at` asc. Default filter: NEW and IN_PROGRESS; FULFILLED and the final states only through `status_filter`. Filters, sort, need, urgency and quantities come from real columns; `extraction` and `urgency_analysis` are returned for display only |
| GET | `/api/v1/requests/by-code/{code}` | dispatcher | `api/routes/requests.py → find_by_code` | path code | `CrisisRequestResponse` | 200, 404 | The request with this reference code, read as the status lookup reads it. 404 `No request has the code '{code}'` |
| GET | `/api/v1/status/{code}` | public | `api/routes/status.py → look_up_status` | path code | `StatusLookupResponse` | 200, 404, 429 | Where a report stands; see "Reference codes". 404 `No report has this code. Check it and try again.` for an unknown or malformed code alike |
| GET | `/api/v1/requests/{request_id}` | dispatcher | `api/routes/requests.py → get_crisis_request` | path UUID | `CrisisRequestResponse` | 200, 404, 422 | The request page's data |
| GET | `/api/v1/requests/{request_id}/dispatches` | dispatcher | `api/routes/requests.py → get_dispatch_history` | path UUID | `DispatchLogItem[]` | 200, 404, 422 | Every dispatch to the request, oldest first (`dispatched_at`, then id). For 6C's request detail |
| GET | `/api/v1/requests/{request_id}/events` | dispatcher | `api/routes/requests.py → get_request_events` | path UUID; query `limit` (1–500, default 100) | `AuditEventItem[]` | 200, 404, 422 | The request's audit events (`dispatched`, `status_changed`, `quantity_corrected`), newest first by id, each with `actor_email`. For the detail page's timeline |
| GET | `/api/v1/requests/{request_id}/messages` | dispatcher | `api/routes/requests.py → get_request_messages` | path UUID | `OutboundMessageItem[]` | 200, 404, 422 | The messages sent (or waiting) to the request's reporter on their channel, newest first. Never the recipient or the text: the kind says what it was. Empty for a web request. See "Telegram and the outbox" |
| GET | `/api/v1/requests/{request_id}/matches` | dispatcher | `api/routes/requests.py → get_resource_matches` | path UUID; query `top_n` (1–20, default 3) | `RequestMatchesResponse` | 200, 400, 404, 409, 422 | The request's requested, fulfilled and remaining quantities, and its matches, scored against the **remaining** need. 409 unless the request is NEW or IN_PROGRESS. Reads `need_type`, `latitude`, `longitude` and `urgency_level` from the indexed columns. 400 when the request has no need type or coordinates. Skips archived and out-of-stock resources in the query itself (`ix_resources_matchable`, ADR 0026), and anything further than 60 km (`MAX_MATCH_RADIUS_KM`, the same at every urgency level; ADR 0015). Order: score desc, distance asc, resource id |
| POST | `/api/v1/requests/{request_id}/dispatch/{resource_id}` | dispatcher | `api/routes/requests.py → dispatch_resource` | path UUIDs; query `quantity` (> 0, default: the remaining need, or 1 when the requested quantity is unknown), `notes` (str) | `DispatchResponse` | 201, 404, 409, 422, 429 | Locks the request, then the resource (ADR 0024). 404: unknown request or resource. 409: the request isn't NEW or IN_PROGRESS, the resource is archived (an archive that commits first wins), or it has less stock than `quantity`. `quantity` may exceed the remaining need. Adds to `fulfilled_quantity`, moves the status automatically (table below), writes audit events, logs `resource_dispatched`. `request_status` in the response is the status after this dispatch. |
| POST | `/api/v1/requests/{request_id}/status` | dispatcher | `api/routes/requests.py → change_request_status` | path UUID; body `StatusChange` | `CrisisRequestResponse` | 200, 404, 409, 422, 429 | The manual transitions in the table below. Locks the request, and for `duplicate` also the target, both in id order (ADR 0024); writes a `status_changed` audit event |
| POST | `/api/v1/requests/{request_id}/quantity` | dispatcher | `api/routes/requests.py → correct_quantity` | path UUID; body `QuantityCorrection` | `CrisisRequestResponse` | 200, 404, 409, 422, 429 | A dispatcher's correction of `requested_quantity` (also when it was unknown). Locks the request. 409 unless NEW or IN_PROGRESS; 422 unless 1–1,000,000. An in-progress request set at or below `fulfilled_quantity` becomes fulfilled (an automatic `status_changed` event). Writes `quantity_corrected` (before/after, reason); `reporter_corrections` is untouched |
| GET | `/api/v1/providers` | dispatcher | `api/routes/providers.py → list_providers` | query `limit` (1–500, default 100) | `ProviderResponse[]` | 200, 422 | By name ignoring case, then id. Bounded, not paged |
| POST | `/api/v1/providers` | admin | `api/routes/providers.py → create_provider` | `ProviderWrite` | `ProviderResponse` | 201, 409, 422, 429 | 409 when the name exists ignoring case. Audit `provider_created` |
| PATCH | `/api/v1/providers/{provider_id}` | admin | `api/routes/providers.py → rename_provider` | path UUID; `ProviderWrite` | `ProviderResponse` | 200, 404, 409, 422, 429 | Rename. Locks the provider. Audit `provider_renamed`. No delete route |
| GET | `/api/v1/resources` | dispatcher | `api/routes/resources.py → list_resources` | query `resource_type` (optional), `include_archived` (default false), `limit` (1–500, default 100) | `ResourceResponse[]` | 200, 422 | By type, then location name ignoring case, then id. Archived ones only when asked. Bounded, not paged |
| GET | `/api/v1/resources/{resource_id}` | dispatcher | `api/routes/resources.py → get_resource` | path UUID | `ResourceResponse` | 200, 404, 422 | Archived ones too |
| GET | `/api/v1/resources/{resource_id}/dispatches` | dispatcher | `api/routes/resources.py → get_resource_dispatches` | path UUID; query `limit` (1–500, default 100) | `ResourceDispatchItem[]` | 200, 404, 422 | Every dispatch from the resource, newest first (`dispatched_at`, then id), with the request it went to as an id and a label (need and place). Archived resources too |
| GET | `/api/v1/resources/{resource_id}/events` | dispatcher | `api/routes/resources.py → get_resource_events` | path UUID; query `limit` (1–500, default 100) | `AuditEventItem[]` | 200, 404, 422 | The resource's own audit events (`resource_created`, `resource_updated`, `stock_changed`, `resource_archived`, `resource_restored`), newest first by id, with `actor_email`. Its dispatches are the requests' events: see `/dispatches`. Archived resources too |
| GET | `/api/v1/audit` | admin | `api/routes/audit.py → list_audit_events` | query `entity_type` (`request`, `resource` or `provider`; optional), `before_id` (int ≥ 1; optional), `limit` (1–500, default 100) | `AuditLogItem[]` | 200, 401, 403, 422 | Every audit event, newest first by id. Keyset paging: pass the smallest id of a page as `before_id` for the next, older one. One query with joins for the actor's email and the labels; the primary key serves the unfiltered log, `ix_audit_events_type_id` (entity_type, id) the filtered one. Never a request's message text or contact details |
| POST | `/api/v1/resources` | admin | `api/routes/resources.py → create_resource` | `ResourceCreate` | `ResourceResponse` | 201, 422, 429 | 422: unknown provider, quantity below 0, coordinates outside `MUMBAI_SERVICE_REGION`, or any extra field (availability is derived). Audit `resource_created` |
| PATCH | `/api/v1/resources/{resource_id}` | admin | `api/routes/resources.py → update_resource` | path UUID; `ResourceUpdate` | `ResourceResponse` | 200, 404, 422, 429 | Provider, location name, coordinates (both or neither, inside the region). The type is fixed and stock moves only through `/stock`: sending either is 422. Locks the resource. Audit `resource_updated` (only the fields that changed) |
| POST | `/api/v1/resources/{resource_id}/stock` | admin | `api/routes/resources.py → change_stock` | path UUID; `StockChange` | `ResourceResponse` | 200, 404, 409, 422, 429 | A signed change with a reason, never an absolute value (ADR 0026). Locks the resource `FOR UPDATE`, as dispatch does. 409 when the result would be below 0. Audit `stock_changed` |
| POST | `/api/v1/resources/{resource_id}/archive` | admin | `api/routes/resources.py → archive_resource` | path UUID | `ResourceResponse` | 200, 404, 409, 429 | Never matched or dispatched until restored. 409 if already archived. Locks the resource. Audit `resource_archived`. No delete route |
| POST | `/api/v1/resources/{resource_id}/restore` | admin | `api/routes/resources.py → restore_resource` | path UUID | `ResourceResponse` | 200, 404, 409, 429 | 409 if not archived. Audit `resource_restored` |
| POST | `/api/v1/channels/telegram/webhook` | public (secret header; per-chat limit) | `api/routes/telegram.py → telegram_webhook` | a Telegram `Update` | `{ok: true}` | 200, 401, 404 | Telegram's webhook (ADR 0033). 404 when the bot isn't configured. 401, storing nothing, unless `X-Telegram-Bot-Api-Secret-Token` matches `TELEGRAM_WEBHOOK_SECRET` (constant time). 200 for every update it handles or ignores, including a body that isn't an update, so Telegram doesn't redeliver it. Not limited per IP (every update comes from Telegram); 10 a minute per chat instead |
| GET | `/api/v1/channels/whatsapp/webhook` | public (verify token) | `api/routes/whatsapp.py → whatsapp_verify` | query `hub.mode`, `hub.verify_token`, `hub.challenge` | `hub.challenge` as `text/plain` | 200, 403, 404, 429 | Meta's webhook verification (ADR 0034). 200 only for `hub.mode=subscribe` with the right verify token (constant time); 403 otherwise; 404 when WhatsApp isn't configured. 10 a minute per IP |
| POST | `/api/v1/channels/whatsapp/webhook` | public (signature; per-sender limit) | `api/routes/whatsapp.py → whatsapp_webhook` | Meta's `whatsapp_business_account` payload | `{ok: true}` | 200, 401, 404 | WhatsApp's updates (ADR 0034). 404 when not configured. 401, storing nothing, unless `X-Hub-Signature-256` is the HMAC-SHA256 of the raw body with the app secret (constant time). 200 once every message in the POST is stored, and for everything ignored; an error only when the API failed, so Meta retries (for up to 7 days). 10 messages a minute per sender |
| POST | `/api/v1/feedback/user` | public | `api/routes/feedback.py → submit_user_feedback` | `UserFeedbackSubmit` | `{success: true}` | 201, 404, 422, 429 | 404 for an unknown `request_id`. `corrected_text` at most 5000 characters |
| POST | `/api/v1/feedback/dispatcher` | dispatcher | `api/routes/feedback.py → submit_dispatcher_feedback` | `DispatcherFeedbackSubmit` | `{success: true}` | 201, 404, 422, 429 | Same. `comment` at most 2000 characters. The dashboard posts here after a dispatch |

## Request lifecycle

States: `new`, `in_progress`, `fulfilled`, `closed`, `cancelled`, `duplicate`. Every change goes
through `services/lifecycle.py → change_status`; no route sets the status itself (ADR 0025).

| From | To | How | Condition |
|---|---|---|---|
| new | in_progress | automatic | the first dispatch |
| in_progress | fulfilled | automatic | after a dispatch, when `fulfilled_quantity >= requested_quantity` |
| in_progress | fulfilled | manual | only when `requested_quantity` is unknown (null) |
| fulfilled | closed | manual | — |
| new, in_progress | cancelled | manual | `reason` required |
| new, in_progress | duplicate | manual | `duplicate_of` required: another existing request, not itself, and not itself a duplicate |
| closed, cancelled, duplicate | — | — | final |

A first dispatch that already meets the need moves new → in_progress → fulfilled in the same
transaction (two audit events). Status codes for `POST /requests/{id}/status`:

| Code | When | Detail |
|---|---|---|
| 200 | the change was made | the updated request |
| 404 | unknown request | `Crisis request {id} not found` |
| 409 | the pair isn't allowed, or isn't allowed by hand (`new`, `in_progress`; `fulfilled` with a known quantity) | `Can't change a request from {current} to {target}[: why]` |
| 422 | unknown status or extra field; `cancelled` without `reason`; `duplicate` without `duplicate_of`, of itself, of an unknown request, or of a request that is itself a duplicate; `duplicate_of` with any other status | a string, or FastAPI's list for schema errors. A duplicate target: `duplicate_of: crisis request {B} is a duplicate of {C}; mark this one as a duplicate of {C}` (or `…; this request is the one it repeats` when C is the request being marked) |
| 429 | over the limit (30 a minute) | as above |

Every dispatch and every status change also writes `audit_events` rows in the same transaction
(`dispatched`: before/after `fulfilled_quantity` and `resource_stock`, plus `dispatch_id`,
`resource_id`, `quantity`; `status_changed`: before/after `status`, `automatic`, and `reason` or
`duplicate_of` when given, or for an automatic change `cause` (`dispatch` or `quantity_correction`)
and `cause_event_id`, the id of that dispatch's or correction's own event; events written before
Phase 6C's fixups have no cause; `quantity_corrected`: before/after `requested_quantity`, and `reason`).
Providers and resources have their own (`entity_type` `provider` or `resource`): `provider_created`,
`provider_renamed`, `resource_created`, `resource_updated`, `stock_changed` (with `change` and
`reason`), `resource_archived`, `resource_restored`. `GET /requests/{id}/events` reads a
request's, `GET /resources/{id}/events` a resource's, and `GET /audit` (admins) all of them.
`actor` is the id of the signed-in user whose call wrote the event (an automatic status change
names the user whose dispatch or correction caused it); `actor_email` is that user's email, from a
join in the same query, or null for a public caller or a user that no longer exists.

## Reference codes, intake and masking

**Reference codes** (ADR 0030). Every request has one: 8 random characters of Crockford base32
(digits and letters without I, L, O and U), from `secrets`, stored and shown as `XXXX-XXXX`,
unique (`uq_crisis_requests_reference_code`; a CHECK keeps the format). About 10^12 values, so
the public lookup's 30 tries a minute can't find codes by guessing. Wherever a code is read
(`/status/{code}`, `/requests/by-code/{code}`) any case is accepted, with or without the dash or
spaces, and I and L are read as 1, O as 0. A new code that is already taken is drawn again, at
most 5 times.

**Intake** (ADR 0030). `services/intake.py → intake` takes one message (channel, external id,
sender, text, and for the web the reporter's corrections) and returns the request and whether
this call created it. Channels: `web` (submit), `telegram` and `whatsapp` (their webhooks).
One request per (channel, external id): a redelivery, or several at once, gets the first one's
request; the same id with another text is a conflict. The request and its `inbound_messages` row
are written in one transaction, so a delivery that fails partway leaves nothing and its retry
creates the request. Submit with no `client_message_id` gets one from the server, so every such
call creates a request, as before.

**The status lookup.** `GET /status/{code}` returns `StatusLookupResponse` and nothing else about
the report: no text, place, need or phone number. `status_changed_at` is the time of the request's
newest `status_changed` audit event, or its arrival if it never changed. A duplicate returns the
status of the request it repeats with `merged: true`; the other request's code is never shown.

**Masking** (ADR 0031). `services/masking.py → mask_phones`, applied only by the `MaskedRequest`
base of the two response schemas. A phone number is whatever `phonenumbers` finds for region IN
(leniency POSSIBLE), plus any run of 8 or more digits with single spaces, dashes or dots inside;
a long number that isn't a phone is masked too. The database, the pipeline, the logs (which never
held the text) and the eval keep the real number.

## Telegram and the outbox

**What a reporter is told** lives in one module, `services/reporter_messages.py`: the status
sentences (also returned by `GET /status/{code}` as `sentence` and `merged_note`), the
acknowledgement, the help and the replies. Plain text, never a dispatcher's reason or note, never
the message's text. The acknowledgement and the first reply a chat gets end with "This is a demo,
not an emergency service. In an emergency, call 112."

**The webhook** (ADR 0033). A private chat's text goes to intake with external id
`<chat>:<message>` and the chat id as sender, and gets an acknowledgement with the code. A
redelivery sends nothing. `/start`, `/help`; `/status` lists the chat's newest 5 reports;
`/status CODE` gives one (only the code and where it stands); a suffix `@samarthansathi_bot` is
accepted; an unknown command gets the help. A refused text gets one reply. A photo, sticker or
anything without text gets "send it as text". An edited message isn't read: it gets one answer
per message, asking for the change as a new message, and changes nothing. Groups and channels,
and their edits, are ignored. An update whose `edit_date` (or `date`, when there is none) is more
than 7 days old is ignored: nothing stored, no reply (ADR 0036). Over 10 messages a minute from one chat (edits included), nothing is stored and one "too many" reply goes out per
window.

**WhatsApp** (ADR 0034). Built and tested end to end on Meta's test number on 12 December 2026;
Meta has since restricted the test account until a business is verified, so it isn't part of the
live demo. Every message in a signed POST is handled before the 200: a text goes to
intake with the WhatsApp message id as external id and the phone number (`from`; Meta's
business-scoped user id `from_user_id` when there is none) as sender, and gets the
acknowledgement. A redelivery sends nothing; a refused text gets one reply. Whole messages are
read as words, in any case: `help` or `start` (the help), `status` (the sender's newest 5
reports), `status CODE`. Media, locations and other non-text messages get one reply asking for
the need as text; reactions, deletes, status updates about our messages, other numbers and other
fields get nothing, and so does a message whose `timestamp` is more than 7 days old (ADR 0036).
10 messages a minute per sender, as on Telegram. A reply goes to
`/v27.0/{phone_number_id}/messages`, a phone number in `to` (a business-scoped user id in
`recipient`): the test number refuses replies to a user id with 131030 (ADR 0034, amendment).
"Sent" means Meta accepted it, not that it was delivered. Refused at once: outside the 24-hour
reply window (131047), not on the test number's list (131030), a bad token, a bad parameter;
retried: rate limits, temporary errors, 5xx, timeouts. Other codes: "WhatsApp refused it (code
N)."; Meta's own words are never stored.

**Status messages** (ADR 0032). A Telegram or WhatsApp request's reporter gets one message per
status change to `in_progress` ("Help is on the way."), `fulfilled`, `cancelled` or `duplicate`,
whatever made the change (dispatch, a manual change, a quantity correction). Not for `new` or `closed`, and
never for a web request.

**The outbox.** Every message is a row of `outbound_messages`, written in the change's
transaction and sent after the commit; unique keys (`ack:<request>`,
`status:<request>:<status>`, `reply:telegram:<chat>:<message>`, `edit:telegram:<chat>:<message>`,
`reply:whatsapp:<message>`, `edit:whatsapp:<message>`) make each one exist once.
Timeouts and 5xx retry (10 s, 1 min, 5 min, 30 min; failed after 5 attempts), a 429 waits
`retry_after`, a 403 or another 400 fails at once. Pending rows older than 24 hours fail at
startup.

## Auth

ADR 0027. Sign in with `POST /auth/login`. The body's `access_token` (a JWT, HS256, 15 minutes,
claims `sub`, `role`, `iat`, `exp`) goes in `Authorization: Bearer …`; keep it in memory only.
The response also sets the refresh cookie:

`refresh_token=<random>; HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth; Max-Age=604800`
(host-only: no `Domain`).

When a call answers 401, `POST /auth/refresh` (with credentials, from an origin in
`CORS_ORIGINS`) returns a new access token and rotates the cookie; with no cookie at all it answers
204 with no body, which the client treats as signed out, like a 401. Refresh and logout are the only
cookie-authenticated routes, so they're the only ones that check `Origin` (the CSRF guard). The
nightly demo reset empties the refresh tokens, so every session ends then.

**`LoginRequest`**: `email` (1–320 characters, trimmed, compared ignoring case), `password`
(1–1024). Extra fields: 422.
**`TokenResponse`**: `access_token`, `token_type: "bearer"`, `expires_in` (seconds, 900),
`user: UserInfo`.
**`UserInfo`**: `id` (UUID), `email`, `role` (`admin` or `dispatcher`).

Demo accounts (seeded, published on the landing page on purpose): `dispatcher@samarthansathi.demo`
/ `demo-dispatcher-2026` and `admin@samarthansathi.demo` / `demo-admin-2026`. <!-- pragma: allowlist secret -->

## Live updates

ADR 0028. `GET /api/v1/stream` with `Authorization: Bearer <access token>` (dispatcher policy).
The token goes in the header, never the URL: the server's access log records URLs. So browsers
read it with `fetch` and a stream reader, not `EventSource` (which can't send headers).

Response: `200`, `Content-Type: text/event-stream`, `Cache-Control: no-cache`,
`X-Accel-Buffering: no`. The body:

```
: connected

data: {"kind": "request_created", "id": "6f1c…"}

: heartbeat

data: {"kind": "resource_changed", "id": "a2b9…"}
```

- **Events** say what changed, never what it says: `kind` and `id` only, no message text and no
  contact details. Refetch through the ordinary routes.

  | kind | sent after | id |
  |---|---|---|
  | `request_created` | a submit that created a request (not a redelivery) | the request |
  | `request_changed` | a dispatch, a status change, a quantity correction | the request |
  | `resource_changed` | a dispatch (its stock), a resource create, edit, stock change, archive or restore | the resource |

- An event is sent only after its transaction commits; a write that fails sends nothing.
- `: heartbeat` comment lines after 25 s of silence keep proxies from closing the connection.
- **The stream ends when the access token expires** (at most 15 minutes). Refresh
  (`POST /auth/refresh`) and reconnect; a 401 on reconnecting means the same.
- **Reconnects:** the dashboard reconnects after a drop with backoff (1 s, doubling, at most 30 s,
  each wait between half and all of that at random), closes the stream while its tab is hidden,
  and refetches once when the tab is visible again. Events missed while disconnected are not
  replayed: refetch on reconnect.
- At most 100 streams are open at once; one more gets `503 {"detail": "Too many live connections
  right now: refresh the page in a minute"}`.
- Writes from outside the API (the nightly reset, a script) send no events.

### Contract changes in Phase 9A

The security audit (docs/security.md, ADR 0035).

| Route | Before | After |
|---|---|---|
| every route | no body limit | 413 over 128 KiB (3 MiB on `POST /channels/whatsapp/webhook`) |
| every route with a body | a NUL in any text was a 500; other control characters were stored | 422 for any C0 control character or DEL (tab, CR and LF allowed) |
| `POST /requests/preview`, `/requests/submit`, `/feedback/user`, `/feedback/dispatcher` | unknown fields ignored | 422, like every other body |
| `POST /feedback/user`, `/feedback/dispatcher` | `corrected_text` and `comment` of any length | at most 5000 and 2000 characters |
| `CrisisRequestResponse`, `CrisisRequestQueueItem` | `extraction.location` and `.affected_count` as extracted | phone numbers masked in both |
| `AuditLogItem.entity_label`, `ResourceDispatchItem.request_label` | the request's place as extracted | phone numbers masked in it |
| Telegram and WhatsApp | a message with a control character failed (Telegram retried it) | answered with the "not a need" reply, nothing stored |

### Contract changes in Phase 8C

| Route | Before | After |
|---|---|---|
| — | — | new: `GET /channels/whatsapp/webhook` (Meta's verification, 10 a minute per IP) and `POST /channels/whatsapp/webhook` (signed, 10 a minute per sender); both 404 until WhatsApp is configured |
| `channel` | `web` and `telegram` in use | `whatsapp` too |
| dispatch, status, quantity | status messages for Telegram requests | also for WhatsApp requests |
| `GET /requests/{id}/messages` | Telegram messages | WhatsApp messages too; `sent` means the channel accepted it |
| settings | — | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` (all four or none), `WHATSAPP_API_BASE` |
| schema | — | none: `channel_enum` already had `whatsapp` (0008) |

### Contract changes in Phase 8B

| Route | Before | After |
|---|---|---|
| `CrisisRequestResponse`, `CrisisRequestQueueItem` | — | adds `channel` |
| `GET /status/{code}` | `code`, `status`, `status_changed_at`, `merged` | adds `sentence` and `merged_note`; the dashboard no longer keeps its own copy |
| — | — | new: `GET /requests/{id}/messages` (dispatcher) |
| — | — | new: `POST /channels/telegram/webhook` (public, secret header, 10 a minute per chat); 404 until the bot is configured; registered for `message` and `edited_message` (an edit gets one "send it as a new message" answer) |
| dispatch, status, quantity | — | a Telegram request's status change also writes an outbound message (no response change) |
| live events | — | `request_changed` also when a message to that request's reporter is sent or fails |
| settings | — | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (both or neither), `TELEGRAM_API_BASE`, `PUBLIC_API_URL` |
| schema | — | migration 0009: table `outbound_messages` (enums `message_kind_enum`, `message_state_enum`); the nightly reset empties it |

### Contract changes in Phase 8A

| Route | Before | After |
|---|---|---|
| `POST /requests/submit` | always 201; every call a new request | optional `client_message_id` (UUID): 201 when created, 200 with the same body when that id was already taken, 409 when it came with another text |
| `POST /requests/submit` and every route returning `CrisisRequestResponse` or `CrisisRequestQueueItem` | the real phone numbers in `raw_text` and `extraction.contact` | masked: all but the last 2 digits are `•` |
| `CrisisRequestResponse`, `CrisisRequestQueueItem` | — | adds `reference_code` (`XXXX-XXXX`) |
| — | — | new: `GET /status/{code}` (public, 30 a minute per IP) |
| — | — | new: `GET /requests/by-code/{code}` (dispatcher) |
| `status_reason`; dispatch `notes`; `reason` and `notes` in audit `changes` (request and resource timelines, the audit log) | as typed | masked the same way; stored as typed |
| `POST /requests/preview` | — | unchanged: not masked |
| logs | `request_processed`: request id, need, urgency, length | adds `channel` |
| schema | — | migration 0008: `crisis_requests.channel` and `.reference_code` (backfilled: `web`, a fresh code); table `inbound_messages`, unique on (channel, external_id); the nightly reset empties it |

### Contract changes in Phase 7C

| Route | Before | After |
|---|---|---|
| — | — | new: `GET /resources/{id}/dispatches`, `GET /resources/{id}/events` (dispatcher) |
| — | — | new: `GET /audit` (admin) |
| `GET /requests/{id}/events` | `AuditEventItem` without the email | adds `actor_email` |
| schema | — | migration 0007: index `ix_audit_events_type_id` (entity_type, id) |

### Contract changes in Phase 7B

| Route | Before | After |
|---|---|---|
| — | — | new: `GET /api/v1/stream` |
| `GET /health` | not limited | 30 per IP per minute (429) |
| `POST /auth/logout` | not limited | 10 per IP per minute (429) |
| every response | — | the security headers above |
| CORS | any method and header from an allowed origin; `Access-Control-Allow-Origin` only to an allowed origin | `GET`, `POST`, `PATCH` with `Authorization`, `Content-Type`; no `Access-Control-Allow-Origin` for other origins, and their preflights are refused |

### Contract changes in Phase 7A

| Route | Before | After |
|---|---|---|
| every route except the public ones | open | needs a token: 401 without one; the admin routes also 403 for a dispatcher |
| — | — | new: `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `GET /auth/me` |
| `allowed_actions` (every `CrisisRequestResponse`) | the request's actions | the caller's: empty for a public submit, the full list for a dispatcher or admin |
| `AuditEventItem.actor` | always null | the user id from the token |

### Contract changes in Phase 6C

| Route | Before | After |
|---|---|---|
| `GET /resources`, `GET /providers` | every row | at most `limit` (default 100, maximum 500; `DEFAULT_LIST_LIMIT`, `MAX_LIST_LIMIT` in `api/routes/resources.py`); providers also ordered by id after the name |
| — | — | new: `GET /requests/{id}/events` |
| `GET /requests/{id}` (and every `CrisisRequestResponse`) | — | new field `allowed_actions` |
| `status_changed` audit events (automatic) | `automatic: true` | also `cause` and `cause_event_id` |

### Contract changes in Phase 6B

| Route | Before | After |
|---|---|---|
| matches | `provider_name`; reasoning had a fourth line, `ℹ️ Status: …`; skipped resources marked unavailable | adds `provider_id` and `availability`; the status line is gone (every match is available); archived and out-of-stock resources are skipped by the query |
| dispatch | — | 409 for an archived resource |
| — | — | new: `/requests/{id}/quantity`, `/providers` (list, create, rename), `/resources` (list, get, create, edit, stock, archive, restore) |

### Contract changes in Phase 6A

| Route | Before | After |
|---|---|---|
| all | status `new`, `in_progress`, `dispatched`, `resolved`, `invalid` | `new`, `in_progress`, `fulfilled`, `closed`, `cancelled`, `duplicate` (migration 0004 maps dispatched → in_progress, resolved → closed, invalid → cancelled) |
| queue | `request_status`, `dispatched_quantity` (always 0) and `location` fields; `urgency_score`, `urgency_level`, `need_type` read from the JSON; payloads typed `object` | those three fields removed; everything from columns; `requested_quantity`, `fulfilled_quantity`, `remaining_quantity` added; payloads typed `EntityExtraction` / `UrgencyAnalysis`; `urgency_score` and `urgency_level` always present |
| matches | a bare `ResourceMatchResponse[]`, scored against the extracted quantity | `RequestMatchesResponse` (`requested_quantity`, `fulfilled_quantity`, `remaining_quantity`, `matches`), scored against the remaining need; 409 for a request that isn't open |
| dispatch | default quantity: the extracted quantity; any status accepted | default: the remaining need; 409 unless new or in_progress; response adds `request_status` and the three quantities |
| get request | — | adds `status_reason`, `duplicate_of` and the three quantities |
| — | — | new: `GET /requests/{id}/dispatches`, `POST /requests/{id}/status` |

400 from preview and submit means the validator rejected the text; the reasons are joined into the
message: `{"detail": "Invalid crisis message: Potential spam content detected; ..."}`.
A message that asks for nothing (a question for information, weather or news chat, thanks, or an
offer of help) is **not** refused: it is stored with `need_type` null, the extraction flag
`not_a_request`, and urgency U5 (score 0), so it sorts last in the queue. A message with any
danger sign it doesn't deny is never treated this way, however it is phrased; a need keyword makes
an information question, thanks or offer a request only together with a request verb ("send",
"need", "chahiye", "bhejo") (Phase 4.4).

### Contract changes in Phase 5A

- The five write routes can answer `429` (rate limits, above). No request or response shape changed.

### Contract changes in Phase 4B

| Route | Before | After |
|---|---|---|
| preview, submit | Questions, thanks and offers of help were scored like any request | 200 / 201; `extraction.flags` contains `not_a_request`, `need_type` is null, urgency U5 |

### Contract changes in Phase 3A

| Route | Before | After |
|---|---|---|
| preview, submit | 400 `detail` was an object `{error, reasons}` | 400 `detail` is a string |
| preview, submit | 500 on a message with 2+ location candidates | 200 / 201; the extraction is flagged `multiple_location_candidates` |
| queue | `limit` unbounded; negative → 500 | `limit` 1–200, else 422 |
| matches | `top_n` unbounded | `top_n` 1–20, else 422 |
| matches | zero-stock, UNAVAILABLE and other-city resources returned; ties in input order | filtered, capped at 60 km; deterministic order |
| dispatch | `quantity <= 0` → 500; unknown resource → 409 | `quantity <= 0` → 422; unknown resource → 404 |
| dispatch | 409 `detail`: "Resource unavailable or insufficient quantity…" | 409 `detail`: "Resource {id} has fewer than {n} units available" |
| feedback (both) | unknown request → 201 `{success: false}` | 404 |
| `/api/v1/health` | always `{status: "ok", service}` | the real check, same as `/health` |
| `/health` 503 | `detail` was an object with the raw database error | `detail` is a string naming the failing dependency |
| any route, unexpected error | 500 plain text (traceback page if `DEBUG=true`) | 500 `{"detail": "Internal server error"}` |
| `POST /api/v1/requests/direct-check` | 200 `{status: "ok"}` | removed (405: the path only matches `GET /requests/{request_id}`) |
| all | `crisis_requests.user_feedback` / `dispatcher_feedback` existed (never returned) | dropped in migration 0002 |

## Schemas

All in `backend/app/schemas/crisis.py`.

**`CrisisRequestCreate`** (request body)

| Field | Type | Rules |
|---|---|---|
| `raw_text` | string | 10–5000 chars (the validator separately rejects more than 500) |
| `corrections` | `SubmitCorrections` | optional; omit when the preview was right |
| `client_message_id` | UUID | optional; the form's id for this message (ADR 0030). Send the same one to retry; a changed text or changed corrections need a new one. Omitted: the server makes one |

**`CrisisMessage`** (preview body): `raw_text` only, same rules.

**`SubmitCorrections`**: `need_type` (a `ResourceType`: `medical`, `food`, `water`, `shelter`,
`rescue`, `transport`, `blankets`, `other`) and/or `location` (string, trimmed, 1–200 chars).
At least one must be set; any other field is 422. A corrected location goes through the same
resolver as an extracted one; if it can't be resolved it's kept as text with no coordinates and
the flag `corrected_location_unresolved`. Every corrected extraction carries the flag
`corrected_by_reporter`, and urgency is scored again.

**`EntityExtraction`**: `need_type`, `need_type_confidence`, `quantity`, `quantity_confidence`,
`location`, `location_confidence`, `location_alternatives` (list of objects), `latitude`,
`longitude`, `contact` (E.164), `affected_count` (string, e.g. `"20 families"`),
`overall_confidence`, `flags` (list of strings). All optional; confidences are 0–1.

**`UrgencyAnalysis`**: `score` (0–100), `level` (string, e.g. `"U1 - Critical"`), `reasoning`
(list of strings), `confidence` (0–1), `flags` (list of strings, optional).

**`RequestPreviewResponse`**: `preview_id`, `raw_text`, `extraction`, `urgency_analysis`, `flags`.

**Quantities** (on the request, queue item, matches and dispatch responses):
`requested_quantity` (units asked for; null when the message gives none), `fulfilled_quantity`
(units dispatched so far), `remaining_quantity` (requested − fulfilled, never below 0; null when
requested is null).

**`CrisisRequestResponse`**: `id`, `reference_code`, `raw_text` (phone numbers masked), `created_at`, `updated_at`, `status`
(`new`, `in_progress`, `fulfilled`, `closed`, `cancelled`, `duplicate`), `status_reason`,
`duplicate_of`, the quantities, `extraction`, `urgency_analysis`, and `allowed_actions`: the
actions this caller may take now (none when signed out, as for a reporter's submit), a subset of `correct_quantity`, `mark_fulfilled`, `close`,
`cancel`, `duplicate` in that order. `allowed_actions` in `services/lifecycle.py` computes it with
the routes' own checks (`ensure_open`'s `DISPATCHABLE` for a correction, `check_transition` for a
status change), so a listed action is accepted, given its input, and an unlisted one is a 409.
Every route that returns `CrisisRequestResponse` includes it.

**`CrisisRequestQueueItem`**: `id`, `reference_code`, `raw_text` (phone numbers masked), `created_at`, `status`, `urgency_score`,
`urgency_level`, `need_type`, the quantities, `extraction` (`EntityExtraction`, for display),
`urgency_analysis` (`UrgencyAnalysis`, for display). In both, `extraction.contact` is masked
too.

**`StatusLookupResponse`**: `code` (as stored, `XXXX-XXXX`), `status` (never `duplicate`),
`status_changed_at`, `merged` (true for a duplicate: `status` is its original's), `sentence` (the
status in one plain sentence, the same words the bot sends), `merged_note` (a sentence for a
merged report, else null).

**`OutboundMessageItem`**: `id`, `kind` (`acknowledgement`, `in_progress`, `fulfilled`,
`cancelled`, `duplicate`, `reply`), `channel`, `state` (`pending`, `sent`, `failed`),
`created_at`, `sent_at`, `attempts`, `last_error` (a plain reason, e.g. "The reporter has blocked
the bot."). No recipient, no text.

`CrisisRequestResponse` and `CrisisRequestQueueItem` carry `channel` (`web`, `telegram`,
`whatsapp`): where the request came in.

**`RequestMatchesResponse`**: the quantities and `matches` (`ResourceMatchResponse[]`).

**`StatusChange`** (request body): `status` (RequestStatus), `reason` (optional; trimmed, 1–500
chars; required for `cancelled`), `duplicate_of` (UUID, only with `duplicate`). Any other field
is 422.

**`DispatchLogItem`**: `dispatch_id`, `resource_id`, `resource_provider`, `quantity_dispatched`,
`dispatched_at`, `notes`.

**`ResourceMatchResponse`**: `resource_id`, `provider_id`, `provider_name`, `availability`
(always `available` here), `resource_type`, `quantity_available`, `location_name`, `distance_km`,
`match_score` (0–1), `is_partial_fulfillment`, `fulfillment_ratio` (0–1), `reasoning` (list of
strings).

**`QuantityCorrection`** (request body): `requested_quantity` (1–1,000,000), `reason` (optional;
trimmed, 1–500 chars). Any other field is 422.

**`AuditEventItem`**: `id` (int; the write order), `occurred_at`, `actor` (the user id from the
caller's token; null for a public caller), `actor_email` (null for a public caller or a user that
no longer exists), `action`, `changes` (`{before, after}`, as listed under "Request lifecycle").

**`AuditLogItem`**: an `AuditEventItem` plus `entity_type` (`request`, `resource` or `provider`),
`entity_id`, `entity_label` and `resource_label`. `entity_label` names the subject: a request by
its need and place (`Water · Dadar`; `Unknown need · place not identified` when the extraction
found neither), a resource by its provider and place, a provider by its name. `resource_label`:
for a `dispatched` event, the resource it came from (provider and place); otherwise null.

**`ResourceDispatchItem`**: `dispatch_id`, `request_id`, `request_label` (need and place, as
above), `quantity_dispatched`, `dispatched_at`, `notes`.

**`ProviderWrite`** (request body): `name` (trimmed, 1–255 chars). **`ProviderResponse`**: `id`,
`name`, `created_at`.

**`ResourceCreate`** (request body): `provider_id`, `resource_type`, `quantity_available`
(0–1,000,000), `location_name` (1–255), `latitude`, `longitude` (inside `MUMBAI_SERVICE_REGION`:
lat 18.85–19.35, lng 72.75–73.10). **`ResourceUpdate`**: any of `provider_id`, `location_name`,
`latitude` with `longitude`. **`StockChange`**: `change` (non-zero, −1,000,000 to 1,000,000),
`reason` (required, 1–500). All three refuse other fields (422).

**`ResourceResponse`**: `id`, `provider_id`, `provider_name`, `resource_type`,
`quantity_available`, `location_name`, `latitude`, `longitude`, `availability` (`available`,
`out_of_stock` or `archived`; derived), `archived_at`, `created_at`, `last_updated`.

**`DispatchResponse`**: `dispatch_id`, `request_id`, `resource_id`, `quantity_dispatched`,
`resource_provider`, `dispatched_at`, `notes`, `message`, `request_status` (after this dispatch),
and the request's quantities after it.

**`UserFeedbackSubmit`**: `request_id` (UUID), `is_correct` (bool), `corrected_text` (optional).

**`DispatcherFeedbackSubmit`**: `request_id` (UUID), `extraction_rating` (1–5, optional),
`matching_rating` (1–5, optional), `comment` (optional).

### Contract changes in Phase 3B

| Route | Before | After |
|---|---|---|
| submit | `confirmed`, `preview_id` accepted and ignored; corrections went to `/feedback/user` as a JSON string | `corrections: {need_type?, location?}` applied and stored (ADR 0017); `confirmed` and `preview_id` removed |
| preview | body `CrisisRequestCreate` | body `CrisisMessage` (`raw_text` only) |
| `/api/v1/health` | the same check as `/health` | removed (404); the dashboard calls `/health` |
| schema | — | table `reporter_corrections` (migration 0003) |

## Frontend usage

`frontend/src/api/client.ts` calls every route above except `GET /auth/me` (the session comes
from login and refresh), through the one axios client; the stream goes through `openStream`
(fetch), and `/health` is called at the server root, derived from `VITE_API_BASE_URL`. Screens
follow the policies (Phase 7C): a dispatcher is never offered a control or link that would answer
403. The Units field
defaults to the matches response's `remaining_quantity`; queue cards show the status label and
"n of m sent" when `requested_quantity` is known. A dispatch whose `request_status` is
`fulfilled` keeps its card until the dispatcher feedback is done, then refreshes the queue. The
report form sends a `client_message_id` per message it sends (a retry reuses it; a changed text
or changed corrections get a new one) and shows the stored request's `reference_code`; the public
`/status` page calls `GET /status/{code}` and shows its `sentence`, the request page lists
`GET /requests/{id}/messages` under "Messages to the reporter", and the dashboard's "Find by code" box calls
`GET /requests/by-code/{code}`.

Request and response types come from the OpenAPI schema: `npm run gen:api` (or `make gen-api`)
writes `frontend/src/api/schema.ts`, and CI fails if the committed file is stale (ADR 0016).
Errors: the client turns any error response into an `Error` whose message is the `detail` string,
or the 422 messages joined with `; `; the dashboard shows it as is.
