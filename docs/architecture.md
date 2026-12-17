# Architecture

This describes the system **as it is today** (after Phase 9: PostgreSQL, migrations, tests and CI, backend fixes, a typed frontend, rules-based NLP measured on a held-out set, deployment, the request lifecycle with several dispatches per request, providers and resource management, accounts and roles, live updates, an idempotent intake service with reference codes, a public status lookup and phone numbers masked by the API, the Telegram and WhatsApp channels with an outbox, the security audit, and the redesigned dashboard with its maps), followed
by known gaps and the target architecture from `docs/gameplan.md` §8. Later phases update it.

## Current system

### Components

| Component | Where | What it does |
|---|---|---|
| Dispatcher dashboard | `frontend/src` (React 18, TypeScript `strict`, Vite, Zustand, Tailwind, axios) | Landing page (`/`), report page (`/report`), status page (`/status`, `/status/:code`), dashboard (`/dashboard`) and a 404 page for anything else; shared styles (buttons, cards, chips, fields, focus ring) in `src/index.css`. On load the dashboard waits for the API, retrying while a sleeping free server wakes (`connectBackend` in `useStore.ts`). Dashboard, the dispatcher workspace (Phase 9C, ADR 0038):
- **Layout by width** (`useMinWidth`). From 1280 px the queue and the open request sit side by side (about 42/58), the selection kept in the URL as `?request=ID`. From 768 px they show one at a time, with "Back to the queue". Below that a row opens `/requests/:id`.
- **The queue** (`components/QueueList.tsx`). Each row shows the urgency chip, need, place, age, status, and "n of m sent" with a bar. The selected row says "Selected" and has `aria-current`. Arrow keys, Home and End move between rows (a roving tabindex) and Enter opens one.
- **Order, filters and refreshes.** Order comes from the API. The status and urgency filters work over the loaded rows ("in this list") and are kept in the URL. A refresh never changes the selection, moves focus or scrolls the list.
- **New requests** are announced politely once per load ("2 new requests"; `arrivals` in the store), never once per event.
- **States and actions.** Stale data is labelled (live stream paused, a failed refresh, offline). "Find by code" (`components/FindByCode.tsx`, `GET /requests/by-code/{code}`) and the "New report" form (the same form as `/report`, with the confirm and correct dialog) are in the top bar.
- **The request panel** (`components/RequestPanel.tsx`) is the same in the pane and on the request page. It shows:
  - the summary, with the masked message;
  - the "Need met" notice and the held feedback form;
  - ranked matches numbered 1, 2, 3, with a small map (`components/MatchesMap.tsx`: the request, the top three matches and dashed straight lines, "straight-line distance, not a route"); once a request is no longer matchable, `SentFromMap` in the same file shows where its dispatches came from;
  - actions, the urgency reasons (leading emoji stripped on display, `utils/reasons.ts`), the extraction, dispatches, messages and the timeline;
  - scores and weights behind one disclosure, the match score called a ranking score, not a probability.
- **Dispatch** (`components/DispatchButton.tsx`). The confirmation names the request, the resource, the units and the stock left. The button is disabled while pending and nothing changes before the server answers. A 409 refetches the matches and the request and asks again.
- **The queue map** (`?view=map`, `components/QueueMap.tsx`, ADR 0040). From 1280 px the list stays on the left and the map takes the right pane; below, the map replaces the list. Request pins (36 px, the U-number) sit in their own Leaflet pane above the resources (22 px, a box glyph); requests at one place merge into a pin with their count. "Show resources" (in the URL) and "Fit to pins"; the map fits once, never on a refresh, and resource pins redraw in place on `resource_changed`. Selecting a pin or row shows a card with "Open details". It has a legend and a summary, lists requests without coordinates under "No place on the map (N)", and has a list of everything on the map.
- **The map itself.** Both maps use `components/LeafletMap.tsx`: Leaflet 1.9 in a lazy chunk, Stadia's dark tiles, pins built as text, never HTML, and bounds limited to the service region.
- **The held feedback form.** It sits in the pane. Its answers are kept in the store (`held`, `drafts`, `keepHeld` in `useStore.ts`) through refetches, reconnects, fulfilment and the request leaving the queue, until it is submitted or dismissed. The queue is refetched when the tab becomes visible again.

Navigation is in the app shell (`components/AppShell.tsx`, ADR 0037): a rail from 1280 px, a top bar from 768 px and a bottom nav below. Dashboard and Resources are for both roles; Providers and Audit log are for admins. |
| Request detail | `src/pages/RequestDetail.tsx`, `components/RequestActions.tsx`, `utils/lifecycle.ts`, `utils/events.ts` | `/requests/:id`, linked from every queue card. Its reference code in the header; need, place, urgency and its reasoning, "n of m sent", status and reason, the duplicate's original, the channel it came in on (`components/ChannelBadge.tsx`, also on the queue cards), dispatch history (`GET /requests/{id}/dispatches`), "Messages to the reporter" (`GET /requests/{id}/messages`, `components/ReporterMessages.tsx`: what each said in plain words, when, and sent, waiting or not sent with the reason; never the recipient) and a timeline of the audit events in plain words (`GET /requests/{id}/events`, `describeEvents`; who did a manual change, the cause of an automatic one; `components/Timeline.tsx`), relative times with the exact time on hover. Actions only where the server allows them (the request's `allowed_actions`, computed by `allowed_actions` in `services/lifecycle.py` from the routes' own checks and the caller's role): correct quantity, mark fulfilled, close, cancel (reason required) and mark as duplicate (an open request from the queue, not this one); cancel and duplicate confirm in a dialog (`components/Dialog.tsx`, ADR 0037: native `<dialog>`, focus kept inside, the page inert, Escape unless a request is in flight, focus returned). The page reloads after every action and when its tab becomes visible again (`useRefetchOnReturn`); the API's 409 and 422 messages are shown as they come |
| Resource screens | `src/pages/Resources.tsx`, `src/pages/ResourceDetail.tsx`, `components/ResourceControls.tsx`, `utils/resources.ts` | `/resources` and `/resources/:id`, for both roles (`/admin` and `/admin/resources` redirect to `/resources`). The list is a table from 1024 px and labelled cards below: type, provider and a place search filter the loaded rows and the columns sort them, all labelled "in this list" (only "Show archived" asks the API again), with an optional map view. Stock, edit, archive and add open in the Dialog (`components/FormParts.tsx`: errors under their fields, the API's refusal inline, a sticky action bar on phones); Change stock previews the result before sending. The page shows type, provider, place, stock and availability, its dispatches (`GET /resources/{id}/dispatches`, each linking to its request) and a timeline (`GET /resources/{id}/events`). For an admin both add the open-demo note and the controls: create (list), edit place and provider, stock as "+ add / − remove" with a required reason, archive (confirmed in a dialog) and restore (`ResourceControls`); for a dispatcher they aren't rendered at all. Live: the list refetches on `resource_changed` (throttled, `LIVE_REFETCH_MS`), the page when an event names its resource |
| Admin screens | `src/pages/admin/` | `/admin/providers` and `/admin/audit`, for admins only (a dispatcher gets a 403 page, and the navigation doesn't offer them). Providers: a sortable table (cards below 1024 px) with a name search over the loaded rows; add and rename in the Dialog (names trimmed). Audit log: every event newest first (`GET /audit`), a type filter (sent to the API), actor and action filters over the loaded entries ("in this list"), each entry's raw fields behind one Details disclosure, "Load older" (`before_id`) and Refresh; each row says when, who (or "Automatic"), the subject (linking to its request, resource or the providers screen) and what changed, through the same `describeEvents` as the timelines. It doesn't follow the stream. Forms check what the API checks (`utils/forms.ts`: unit bounds, the Mumbai region, name and reason lengths, mirroring the backend constants) and still show the API's message when it refuses. Page state is local to each page; only the queue and matches live in the Zustand store |
| Report form and status page | `components/CreateRequestForm.tsx`, `components/ReportConfirmation.tsx`, `pages/StatusPage.tsx`, `utils/reportStatus.ts` | The form sends a `client_message_id` per message it sends: a retry after a timeout reuses it, a changed text or changed corrections get a new one, so a slow wake-up can't create two requests (ADR 0030). The first button reviews ("Review report"); the dialog sends, and a failed send keeps the dialog, the preview and the corrections. Not-a-need flags and an unresolved place are said in words. Once stored it shows the code large, with a copy button, a line on what happens next, how updates arrive and a link to `/status/{code}`. The status page (public) shows the API's plain sentence for the status (`sentence`, from `services/reporter_messages.py`, the words the bot sends too) and when it last changed; a merged duplicate says so. No timer: a Refresh button with "Checked at HH:MM", and a refetch when the tab becomes visible again. The landing and report pages link to it ("Check a report") and to the bot ("Report on Telegram: @samarthansathi_bot", `components/TelegramLink.tsx`); the report page and the receipt say "Public demo, not monitored. In an emergency in India, call 112." |
| API types | `frontend/src/api/schema.ts` (generated), `backend/scripts/export_openapi.py` | `npm run gen:api` imports the app (no database), exports its OpenAPI schema and runs `openapi-typescript`; `client.ts` names the types it uses. CI regenerates and fails on a diff (ADR 0016) |
| Frontend checks | `vitest`, React Testing Library, `typescript-eslint`, `tsc --noEmit` | `npm test` (jsdom; HTTP faked at the axios adapter, `src/test/fakeApi.ts`), `npm run lint` and `npm run typecheck`, all gates in CI; lint and typecheck also in pre-commit |
| API | `backend/app/main.py`, `backend/app/api/` (FastAPI) | REST endpoints under `/api/v1`, plus `/`, `/health` and `/health/live`. A global handler turns unexpected errors into a generic 500 and logs the traceback (ADR 0014) |
| Pipeline | `services/pipeline.py → analyze_message`, `analyze_submission` | Validate, extract (location resolved once), score; submit then applies the reporter's corrections (`apply_corrections`: same resolver for a corrected place, urgency scored again; ADR 0017). Preview and intake run it in a worker thread (`run_in_threadpool`), so spaCy and Nominatim never block the event loop |
| Intake | `services/intake.py → intake`, table `inbound_messages` | ADR 0030. One entry point for every channel: an `InboundText` (channel `web`, `telegram` or `whatsapp`; the channel's message id; the sender, null for the web; the text; the web form's corrections). A message already taken returns its request without running the pipeline (a different text: `MessageConflict`, 409). Otherwise the read's transaction ends, the pipeline runs, and one transaction inserts the request (with a fresh code, `unused_code`) and claims the message with `INSERT … ON CONFLICT DO NOTHING` on the unique (channel, external_id): if another delivery of it committed first, this one rolls back and returns that one's request. Three adapters: submit for the web (201 created, 200 already taken), the Telegram webhook and the WhatsApp webhook; for a channel that can be answered the acknowledgement is written in the claiming transaction |
| Telegram | `api/routes/telegram.py`, `services/telegram.py` | ADR 0033. The webhook (secret header, constant-time check; 404 until configured) parses the update (private chats only), applies the per-chat limit, and hands a text to intake (`<chat>:<message>`, the chat id as sender) or answers a command; every answer is an outbox row. `TelegramTransport` posts `sendMessage` with httpx and maps Telegram's answers to sent, retry (timeouts, 5xx, 429 with `retry_after`) or refused (403, 400). At startup, in the background: `setWebhook`, then the outbox sweep (`startup_jobs` in `main.py`) |
| WhatsApp | `api/routes/whatsapp.py`, `services/whatsapp.py`, `services/conversation.py` | ADR 0034. Meta's verification (GET, verify token in constant time) and updates (POST, `X-Hub-Signature-256` over the raw body before parsing); both 404 until all four settings are set. Every message of every entry and change is handled inline: a text to intake (the message id; the phone number, else Meta's business-scoped user id, as sender: ADR 0034's amendment), `help`/`start`/`status` as words, anything else one reply or nothing (reactions, status updates about our messages). `WhatsAppTransport` posts to the Graph API (v27.0, the token in the Authorization header) and maps Meta's error codes to sent, retry or refused. `conversation.py` holds what both chat channels share: a reply with the first-time notice, the per-sender limit, the status answers |
| Outbox | `services/outbox.py`, `services/reporter_messages.py`, table `outbound_messages` | ADR 0032. `enqueue` writes a message in the change's transaction, unique on its key. An `after_flush` listener turns each new `status_changed` audit event of a Telegram request into a status message (`in_progress`, `fulfilled`, `cancelled`, `duplicate`). After the commit the in-process `sender` claims each row (a conditional update with a 2-minute lease), sends it as a task, and records sent, a retry timer, or failed; a rollback drops them. One recipient's messages go one at a time in id order, retries included; different recipients in parallel. Startup expires rows pending over 24 hours and sends the rest. Every text a reporter reads is in `reporter_messages.py` |
| Reference codes | `services/reference_codes.py` | 8 characters of Crockford base32 from `secrets`, stored and shown as `XXXX-XXXX`; `normalize` reads any case, with or without the dash, I and L as 1, O as 0. Unique and format-checked in the database |
| Status lookup | `api/routes/status.py → look_up_status` | `GET /status/{code}`, public, 30 a minute per IP: the code, the status, when it last changed (the newest `status_changed` audit event, else the arrival) and `merged`. A duplicate shows its original's status, never its code. One generic 404 |
| Masking | `services/masking.py → mask_phones, mask_changes`, `schemas/crisis.py → MaskedRequest, MaskedNotes, AuditEventItem` | ADR 0031. Every response with a stored request masks `raw_text`, `extraction.contact` and `status_reason`: all digits but the last 2 of every number `phonenumbers` finds for IN, and of any run of 8+ digits. Dispatch notes and the `reason` and `notes` in audit changes are masked the same way. Only there: storage, the pipeline and the eval keep the real number; preview isn't masked |
| Validator | `services/validator.py` | Spam keywords, length 10–500, crisis-keyword check |
| Extraction | `services/hybrid_extraction.py` → `extraction.py`, `intent.py` | Need type (whole-word keywords and negation-aware signs; place names and flood descriptions masked; primary by the labelling guide's order; `other` when none is named), non-requests flagged (`intent.py`), quantity (units of the main need, "a"/"an" = 1, the head-count for food, water and blankets, per the labelling guide), location (a gazetteer name anywhere in the message first; then Hinglish postpositions, prepositions, a sign-off and spaCy NER; extra candidates are flagged; fuzzy matches below 0.8 are rejected), phone (`phonenumbers`). One spaCy model (`extraction.nlp`, used for place names) |
| Geocoding | `services/geocoding.py`, `services/location.py` | An exact landmark name first, then fuzzy matching on its distinctive words, against 49 hard-coded Mumbai landmarks (`MUMBAI_LANDMARKS` in `location.py`; docs/nlp.md, "Bug fixes after the freeze"); OSM Nominatim fallback behind `GEOCODING_EXTERNAL_ENABLED` (3 s timeout, at most 1 request/s via geopy's `RateLimiter`, `lru_cache` of 512 answers; failures aren't cached) |
| Urgency scorer | `services/urgency.py` | Life-threatening and high-urgency keyword points, need-type points, two understatement bonuses → score 0–100; non-requests U5, every other request at least U3, at most U4 when the sender says it can wait → U1–U5 |
| Matching | `services/matching.py`, `utils/geo.py` | Haversine distance (once per resource) + quantity fit, weighted by urgency level. The matches query skips archived and empty resources in SQL (ADR 0026); Python skips anything further than 60 km, at every level (ADR 0015). Ties: distance, then id |
| Dispatch | `api/routes/requests.py → dispatch_resource` | Locks the request, then the resource (ADR 0024); only an open request takes dispatches, and only an unarchived resource sends them. Decrements stock, adds to the request's `fulfilled_quantity`, logs the dispatch, moves the status automatically and writes audit events, all in one transaction. A plain read after a miss tells 404 from 409 |
| Lifecycle | `services/lifecycle.py` | The transition table (`TRANSITIONS`), checked by `check_transition` on plain values and applied by `change_status`, which returns the audit event; `advance_after_dispatch` and `fulfil_if_met` make the automatic moves (ADR 0025), after a dispatch or a quantity correction. `POST /requests/{id}/status` makes the manual ones |
| Providers and resources | `api/routes/providers.py`, `api/routes/resources.py` | List, create and rename providers; list, create, edit, change stock (a signed delta with a reason, under the row lock), archive and restore resources. No deletes; availability derived (ADR 0026) |
| Audit | `models/audit.py`, table `audit_events`; `services/audit.py`, `api/routes/audit.py` | One row per dispatch, status change, quantity correction and provider or resource write, in the change's transaction; `actor` is the signed-in user's id (null for a public caller); never the message text. Read through one query (`audit_items`) that outer-joins the actor's email and the columns of a readable label for the subject (a request's need and place, a resource's provider and place, a provider's name, and for a dispatch the resource it came from): the request and resource timelines and the admins' `GET /audit` (keyset paging on the id) |
| Health | `api/health.py → health_check`, `liveness` | `/health`: spaCy loaded and `SELECT 1`, for people, the dashboard and `smoke.sh`. `/health/live`: no database call, not in the schema, for Render's probe every few seconds (ADR 0022 amendment), so the probe doesn't keep Neon awake |
| Live updates | `services/live.py`, `api/routes/stream.py`; `frontend/src/api/sse.ts`, `utils/useLiveEvents.ts` | ADR 0028. Routes `announce(db, kind, id)` inside their transaction; an `after_commit` hook publishes to an in-process `Broker` (one queue per open stream), a rollback drops. `GET /api/v1/stream` (dispatcher) sends `data: {"kind", "id"}` events (never message text), a heartbeat every 25 s, at most 100 streams, and ends when the access token expires. The dashboard reads it with `fetch` (the token stays in the header), closes it while the tab is hidden, reconnects with capped backoff and jitter, refreshes on a 401; it refetches the queue at most once every 2 s for request events, and the detail page refetches when an event names its request; every page that follows the stream also refetches each time a stream opens, the first included, since events sent while none was open are lost. The hook reports its state (`useLiveState`: off, connecting, live, reconnecting), and `components/LiveStatus.tsx`, beside the account menu, shows "Live" or, once no stream has been open for `LIVE_STATUS_GRACE_MS` (10 s, longer than the token-expiry reconnect), "Reconnecting… updates paused" (text and an icon, `role="status"`) |
| Security headers and CORS | `core/security_headers.py`, `frontend/vercel.json` | A pure ASGI middleware puts nosniff, no-referrer, HSTS (one year), frame DENY and `Cross-Origin-Resource-Policy: same-site` on every API response (the 500 handler adds them too). CORS: Starlette's stock middleware, only `CORS_ORIGINS`, methods GET/POST/PATCH, headers Authorization/Content-Type; another origin never gets `Access-Control-Allow-Origin`, so browsers refuse it. The dashboard's Vercel headers: a strict CSP (`default-src 'self'`, `img-src` adds only Stadia's tile host (ADR 0038), `connect-src` the API's origin, `frame-ancestors 'none'`, `object-src 'none'`), nosniff, no-referrer, frame DENY, a Permissions-Policy turning off camera, microphone, location, payment and USB, and `Cross-Origin-Opener-Policy: same-origin` |
| Input limits | `core/body_limit.py`, `schemas/base.py` | A pure ASGI middleware, innermost, answers 413 for a body over 128 KiB (3 MiB on the WhatsApp webhook), by Content-Length or by counting. Every request body inherits `InputModel`: unknown fields and control characters are a 422; intake refuses control characters in chat texts. Database errors hide their bound values (`hide_parameters`). ADR 0035, docs/security.md |
| Database | `core/database.py`, `models/`, `alembic/versions/` | PostgreSQL only, via async SQLAlchemy 2.0 and asyncpg. Engine and sessions are created lazily (`get_engine`, `get_sessionmaker`). The schema comes from Alembic migrations, never from the app. TLS (ADR 0029): a URL asking for TLS (`require` and up, as Neon's does) is verified in full by both drivers against the system CA bundle: asyncpg with a verifying SSL context (`asyncpg_engine_args`), libpq/Alembic with `sslmode=verify-full`, `sslrootcert` and `channel_binding=require`; a failure stops the container at its migration step |
| Settings | `core/config.py → get_settings` | pydantic-settings, built once on first use from the environment and `backend/.env`. `DATABASE_URL` may be any PostgreSQL URL (e.g. Neon's, with `sslmode`); it is stored in asyncpg form (`to_asyncpg_url`) and Alembic uses `to_psycopg2_url` (ADR 0022) |
| Rate limits | `core/rate_limit.py` | Per-IP limits per minute on the write routes (preview 30, submit 10, dispatch 30, status 30, quantity 30, stock 30, provider and resource forms 20, feedback 10), `/health` 30, logout 10 and the status lookup 30 (every public route but `/` and `/health/live`; a test walks the routes), counted in process; the Telegram and WhatsApp webhooks are limited per sender instead (10 a minute each), since every update comes from Telegram's or Meta's addresses, and Meta's verification GET 10 a minute per IP; 429 over the limit. The client address is the `TRUSTED_PROXY_HOPS`-th `X-Forwarded-For` entry from the right (ADR 0023) |
| Seed | `seed_resources.py → seed_resources`, `seed_statements` | Upserts 33 demo providers and 33 demo resources with deterministic ids (`provider_seed_id`, `seed_id`: uuid5 of the provider name), restoring stock and un-archiving |
| Demo reset | `reset_demo.py`, `.github/workflows/demo-reset.yml` | Scheduled nightly (02:47 IST, backup 04:13 IST; GitHub starts them 11 to 18 hours late) and by hand: migrate, `TRUNCATE` every app table, seed, in one transaction; then six sample reports through `intake` (ADR 0039). A scheduled run skips (exit 0, nothing changed) if all six samples were received in the last 12 hours (`DEMO_RESET_SKIP_WITHIN_HOURS`, set on `schedule` events only); by hand it always resets. Refuses without `DEMO_RESET_CONFIRM=yes`; logs host and database only |
| Demo banner | `frontend/src/components/DemoBanner.tsx` | "Public demo · data resets once a day · please don't enter real personal information" above every page |
| NLP eval | `backend/eval/` (`dataset.py`, `metrics.py`, `run.py`), `docs/nlp-labelling.md` | Labelled-message CSV format and its checker (`make eval-check`); `make eval` runs `analyze_message` on every row offline (Nominatim off, no database) and scores need type, non-request detection, location, quantity and urgency, including the critical-miss rate, overall and per tag (ADR 0018, `docs/nlp.md`). Output: Markdown on screen, JSON in `backend/eval/results/` (gitignored), and optionally a metrics-only JSON for committing. `SPLIT=test` runs only with a matching `EXPECTED_SHA256`. Data: `data/dev.csv` and `data/test.csv` (scored once in Phase 4.5, then committed); metrics-only JSONs in `metrics/` |
| Logging | `utils/logger.py` | Every record (app and uvicorn) as one JSON line on stdout; no files. Audit events `request_processed` (id, channel, need type, urgency level, message length; never the text, the sender or the code) and `resource_dispatched` |

All of the NLP is rules plus pretrained spaCy (`en_core_web_md`) components. Nothing is trained on
project data.

### Auth

ADR 0027. Two roles, `dispatcher` and `admin`, in the `users` table. There is no sign-up: the seed
creates the two demo accounts, and the nightly reset restores them. Passwords are argon2id at 19 MiB
(`services/auth.py`). Login returns a 15-minute JWT, which the dashboard keeps in memory, and sets
a 7-day refresh cookie (`HttpOnly; Secure; SameSite=Lax`, host-only, `Path=/api/v1/auth`) whose
SHA-256 is stored in `refresh_tokens`. Each refresh rotates the token. Replaying an
already-rotated token revokes its whole family. Every route declares one policy from
`api/policies.py` (`public`, `require_dispatcher`, `require_admin`), and
`tests/test_auth_policies.py` fails on a route without one. Refresh and logout check `Origin`
against `CORS_ORIGINS`.

Frontend: `store/useSession.ts` restores the session once on load (`POST /auth/refresh`). While a
sleeping server wakes, it shows the waking message and retries like `connectBackend`. `api/client.ts`
adds the token to every call. On a 401 it refreshes once and retries once (refreshes are shared, so
two 401s cause one refresh). If that fails, `components/RequireAuth.tsx` sends the user to
`/login?next=…`. Protected pages: `/dashboard`, `/requests/:id`, `/resources` and `/resources/:id`
for both roles, `/admin/providers` and `/admin/audit` for admins only. The screens match the
policies (Phase 7C): the navigation (`components/AppShell.tsx`) and every control are offered only
to a role the server would let through, so nobody gets a button or link that answers 403; the
server stays the authority (route policies, a request's `allowed_actions`). `/`, `/report`,
`/status` and `/login` are public.

### Request flow

```mermaid
flowchart LR
  UI["Report page and the dashboard's<br/>New report form"] -->|POST /requests/preview| PV["preview route"]
  UI -->|POST /requests/submit| SB["submit route<br/>(the web adapter)"]
  SB --> IN["intake<br/>one request per channel + message id"]
  PV & IN --> VAL["validator"]
  VAL --> EXT["hybrid extraction<br/>keywords, regex, spaCy NER"]
  EXT --> GEO["geocoding<br/>landmarks, then Nominatim"]
  GEO -.->|"HTTPS, worker thread, 1 req/s, cached"| NOM[("OSM Nominatim")]
  GEO --> URG["urgency scorer"]
  IN --> DB[("crisis_requests<br/>indexed columns + JSONB explanations, reference code")]
  IN --> INB[("inbound_messages")]
  PUB["status page"] -->|GET /status/code| STL["status lookup"] --> DB
  UI -->|GET /requests/queue| Q["queue route<br/>ORDER BY urgency_score DESC, created_at"] --> DB
  UI -->|GET /requests/id/matches| MT["matching"] --> RDB[("resources")]
  UI -->|POST /requests/id/dispatch/rid| DSP["dispatch<br/>lock request, then resource"] --> RDB
  DSP --> DB
  DSP --> LOGS[("dispatch_logs")]
  DSP --> AUD[("audit_events")]
  ST["status action<br/>lock request"] --> DB
  ST --> AUD
  UI -->|POST /feedback/user| FB[("feedback_user")]
  IN --> RC[("reporter_corrections")]
  UI -->|POST /feedback/dispatcher| FD[("feedback_dispatcher")]
```

#### From Telegram and WhatsApp to the reporter's phone

```mermaid
flowchart LR
  TG["Telegram"] -->|"POST /channels/telegram/webhook<br/>secret header"| WH["Telegram webhook<br/>parse, per-chat limit"]
  WA["WhatsApp (Meta)"] -->|"POST /channels/whatsapp/webhook<br/>X-Hub-Signature-256 on the raw body"| WW["WhatsApp webhook<br/>every entry, change, message;<br/>per-sender limit"]
  WH -->|text| IN["intake<br/>(channel, message id) unique"]
  WW -->|text| IN
  WH -->|command| CMD["/start, /help, /status<br/>help, start, status (WhatsApp)"]
  WW -->|word| CMD
  IN --> DB[("crisis_requests<br/>inbound_messages")]
  IN -->|"same transaction"| OB[("outbound_messages<br/>ack:request")]
  CMD --> OB
  DSP["dispatch, status change,<br/>quantity correction"] --> AUD[("audit_events<br/>status_changed")]
  AUD -->|"after_flush listener"| OB2[("outbound_messages<br/>status:request:status")]
  OB & OB2 -->|"after commit"| SND["sender (in process)<br/>claim, send, retry timers"]
  SND -->|"sendMessage (httpx)"| TG
  SND -->|"/v27.0/{phone id}/messages<br/>Bearer token (httpx)"| WA
  SND -->|"sent / failed"| OB
  WH -->|"200 once stored"| TG
  WW -->|"200 once stored"| WA
```

Both webhooks answer 200 once every message is stored and its reply is an outbox row; the send
runs as a task afterwards. Anything but a 200 makes Telegram or Meta deliver again, and intake
makes that a redelivery. A message sent more than 7 days ago is answered 200 and ignored: no genuine
delivery is that old, only a replay (ADR 0036).

```mermaid
sequenceDiagram
  actor D as Dispatcher
  participant UI as React dashboard
  participant API as FastAPI
  participant NLP as extraction / geocoding / urgency
  participant DB as Database
  D->>UI: type SOS text (New report)
  UI->>API: POST /api/v1/requests/preview
  API->>NLP: validate, extract, geocode, score (worker thread)
  API-->>UI: extraction + urgency (not stored)
  D->>UI: Correct, or Incorrect with a need type and/or place
  UI->>API: POST /api/v1/requests/submit {raw_text, corrections?, client_message_id}
  API->>DB: already taken? then 200 with that request (no pipeline)
  API->>NLP: the pipeline again, then the corrections (worker thread)
  API->>DB: INSERT crisis_requests (corrected values, reference code) [+ reporter_corrections], INSERT inbound_messages ON CONFLICT DO NOTHING, COMMIT
  API-->>UI: 201 with the reference code (phone numbers masked)
  UI->>API: POST /api/v1/feedback/user (confirmed previews only)
  UI->>API: GET /api/v1/requests/queue
  D->>UI: Find Resources
  UI->>API: GET /api/v1/requests/{id}/matches
  API->>DB: SELECT resources WHERE resource_type = need
  API-->>UI: quantities + top 3 within 60 km for the remaining need, with reasoning
  D->>UI: Dispatch N (default: the remaining need)
  UI->>API: POST /api/v1/requests/{id}/dispatch/{resource_id}?quantity=N
  API->>DB: SELECT request FOR NO KEY UPDATE (409 unless new or in_progress)
  API->>DB: SELECT resource FOR UPDATE WHERE quantity >= N
  API->>DB: stock -= N, fulfilled += N, INSERT dispatch_logs, status moves, INSERT audit_events, COMMIT
  API-->>UI: 201 with request_status, 404 if either doesn't exist, 409 if closed or short of stock
  UI->>API: GET /api/v1/requests/queue and /requests/{id}/matches (refresh)
  D->>UI: rate the match
  UI->>API: POST /api/v1/feedback/dispatcher
```

The dispatch locks prevent double-dispatch: 20 concurrent single-unit dispatches against stock 5
produce exactly 5 successes and 15 conflicts (409). Since Phase 6 `tests/test_concurrency.py` also
checks that several resources filling one request make it FULFILLED exactly once, that no dispatch
lands after a cancel commits, that crossed dispatches (2 requests × 2 resources) never
deadlock, and that marking A and B as duplicates of each other at once never lets both succeed. Each runs five rounds in CI, on committed rows and separate connections.

### Request lifecycle

```mermaid
stateDiagram-v2
  [*] --> new: submit
  new --> in_progress: first dispatch (automatic)
  in_progress --> fulfilled: dispatches meet the need (automatic)
  in_progress --> fulfilled: by hand, only when the quantity is unknown
  fulfilled --> closed: by hand
  new --> cancelled: by hand, with a reason
  in_progress --> cancelled: by hand, with a reason
  new --> duplicate: by hand, with duplicate_of
  in_progress --> duplicate: by hand, with duplicate_of
  closed --> [*]
  cancelled --> [*]
  duplicate --> [*]
```

The table lives in `services/lifecycle.py → TRANSITIONS`; `docs/api.md` lists it with the status
codes (ADR 0025).

### Lock order

Every path that changes a request locks its row first (`lock_request`, `SELECT … FOR NO KEY
UPDATE`); marking a duplicate locks the request and its target, lower id first, so it can check
the target isn't itself a duplicate. Dispatch then locks the resource (`SELECT … FOR UPDATE WHERE
quantity_available >= n`); status actions and quantity corrections lock only requests. A resource's stock change, edit,
archive and restore lock only that resource (`lock_resource`, `FOR UPDATE`, as dispatch does), and
a provider rename only the provider (ADR 0026). Nothing locks a resource and then a request, or a
higher request id and then a lower one, and nothing holding a provider waits for anything, so two
transactions can never each hold a lock the other is waiting for (ADR 0024). `FOR NO KEY UPDATE`
leaves foreign-key checks from dispatch logs, feedback, `duplicate_of` and resources' `provider_id`
free to proceed.

Every dispatch, status change, quantity correction, and provider and resource write writes its
`audit_events` rows in the same transaction, so a rolled-back change leaves no event.

### Resources and availability

A resource's availability is derived, never stored (ADR 0026): `archived` when `archived_at` is
set, else `out_of_stock` at 0, else `available` (`availability` in `models/crisis.py`). Matching
filters archived and empty resources in its SQL query; dispatch's locked SELECT checks
`archived_at` too. Stock moves only by dispatch or by a signed change with a reason. Nothing is
deleted: resources are archived, and `dispatch_logs` refuses (`ON DELETE RESTRICT`) to lose a
resource that has history.

### Data model

Created by `backend/alembic/versions/0001_baseline.py`; `0002` drops the two unused feedback columns; `0003` adds `reporter_corrections`; `0004` replaces the status enum (new type, column converted with `USING`, partial queue index recreated), adds the quantity, reason and duplicate columns (backfilled), and `audit_events`; `0005` adds `providers` (one per former `provider_name`), replaces `availability_status` with `archived_at`, and makes dispatch logs `ON DELETE RESTRICT`; `0006` adds `users` and `refresh_tokens`; `0007` adds the audit log's (`entity_type`, `id`) index; `0008` adds `crisis_requests.channel` and `.reference_code` (backfilled: `web` and a fresh code) and `inbound_messages`; `0009` adds `outbound_messages`. Ids and foreign keys are native PostgreSQL
`UUID`; analysis payloads are `JSONB`; every timestamp is `timestamptz` defaulting to `now()`.

| Table | Columns | Constraints and indexes | Notes |
|---|---|---|---|
| `crisis_requests` | `id`, `raw_text`, `channel` enum (web, telegram, whatsapp), `reference_code` (`XXXX-XXXX`), `created_at`, `updated_at`, `extraction` JSONB, `urgency_analysis` JSONB, `urgency_score` int (not null), `urgency_level` (not null), `need_type`, `latitude`, `longitude`, `status` enum (new, in_progress, fulfilled, closed, cancelled, duplicate), `status_reason`, `duplicate_of` (FK to `crisis_requests`), `requested_quantity`, `fulfilled_quantity` (not null, default 0) | `CHECK (requested_quantity > 0)`, `CHECK (fulfilled_quantity >= 0)`, `CHECK ((status = 'duplicate') = (duplicate_of IS NOT NULL))`, `CHECK (duplicate_of <> id)`, `CHECK` on the code's format, unique `reference_code`; `ix_crisis_requests_queue` (status, urgency_score DESC, created_at) serves the filtered queue and status filters; partial `ix_crisis_requests_queue_active` (urgency_score DESC, created_at) WHERE status IN (new, in_progress) serves the default queue the dashboard calls; both match the queue's ORDER BY so Postgres stops at LIMIT without sorting; indexes on `need_type`, `urgency_level`, (`latitude`, `longitude`) and `created_at` | The five real columns copy values that also sit in the JSONB payloads; `submit_crisis_request` writes both from the same objects (and `requested_quantity` from the extraction's quantity); matching and the queue read the columns. `fulfilled_quantity` always equals the sum of the request's dispatch logs (updated under the request's lock) |
| `inbound_messages` | `id` bigint identity, `channel` enum, `external_id`, `sender` (null for the web), `request_id` FK (not null, ON DELETE CASCADE), `received_at` | unique (`channel`, `external_id`); index on `request_id` | One row per message a channel delivered, written in its request's transaction; no message text (the request holds it). Makes intake idempotent (ADR 0030) |
| `outbound_messages` | `id` bigint identity, `key`, `channel` enum, `recipient`, `request_id` FK (nullable, ON DELETE CASCADE), `kind` enum (acknowledgement, in_progress, fulfilled, cancelled, duplicate, reply), `text`, `state` enum (pending, sent, failed), `attempts`, `next_attempt_at`, `last_error`, `created_at`, `sent_at` | unique `key`; `CHECK (attempts >= 0)`; index on `request_id`; partial `ix_outbound_messages_pending` (`created_at`) WHERE state = 'pending' for the startup sweep | The outbox (ADR 0032): one row per message to a reporter, written in the change's transaction. `recipient` (a chat id or WhatsApp number) is never returned by any route |
| `providers` | `id`, `name`, `created_at` | unique index on `lower(name)` | No contact or personal data. Seed and 0005 ids: `uuid5(SEED_NAMESPACE, "provider:" + lower(name))` |
| `resources` | `id`, `resource_type` enum (medical … other), `provider_id` FK (not null), `quantity_available`, `latitude`, `longitude`, `location_name`, `archived_at`, `created_at`, `last_updated` | `CHECK (quantity_available >= 0)`; indexes on `resource_type`, `provider_id`, (`latitude`, `longitude`); partial `ix_resources_matchable` (`resource_type`, `quantity_available`) WHERE `archived_at IS NULL` serves the matching query | Availability is derived from `archived_at` and stock (ADR 0026). The type never changes after create |
| `dispatch_logs` | `id`, `request_id` FK (ON DELETE CASCADE), `resource_id` FK (ON DELETE RESTRICT), `dispatched_quantity`, `dispatched_at`, `notes` | `CHECK (dispatched_quantity > 0)`; indexes on `request_id`, `resource_id`, `dispatched_at` | |
| `feedback_user` | `id`, `request_id` FK, `is_correct`, `corrected_text`, `created_at` | FK to `crisis_requests` | |
| `feedback_dispatcher` | `id`, `request_id` FK, `extraction_rating`, `matching_rating`, `comment`, `created_at` | FK to `crisis_requests` | |
| `reporter_corrections` | `request_id` (PK, FK), `corrected` JSONB, `original_extraction` JSONB, `original_urgency` JSONB, `created_at` | one row per corrected request | Labelled data for Phase 4: join `crisis_requests.raw_text` (ADR 0017) |
| `audit_events` | `id` bigint identity, `occurred_at`, `actor` (the user's id; null for a public caller), `action`, `entity_type` (`request`, `resource`, `provider`), `entity_id`, `changes` JSONB `{before, after}` | index (`entity_type`, `entity_id`, `id`) for one entity's history; index (`entity_type`, `id`) for the audit log filtered by type (0007); no FK, so every entity type shares it | The id orders events written in the same transaction, which share `occurred_at` (ADR 0025) |

Enums are stored by value (`in_progress`), the same strings the API returns (`enum_values` in
`models/crisis.py` is passed as SQLAlchemy's `values_callable`).
Seed data: 33 resources (medical, food, water, shelter, rescue only), with ids from
`seed_id(provider_name)`, and their 33 providers, with ids from `provider_seed_id(name)`.

```mermaid
erDiagram
  crisis_requests ||--o{ dispatch_logs : has
  crisis_requests ||--o{ inbound_messages : "made from"
  crisis_requests ||--o{ outbound_messages : "messages about"
  providers ||--o{ resources : holds
  resources ||--o{ dispatch_logs : has
  crisis_requests ||--o{ feedback_user : has
  crisis_requests ||--o{ feedback_dispatcher : has
  crisis_requests ||--o| reporter_corrections : has
  crisis_requests |o--o{ crisis_requests : "duplicate_of"
  crisis_requests ||..o{ audit_events : "entity_id (no FK)"
```

## Deployment

ADR 0008 (free tiers), ADR 0022 (shape), runbook in `docs/deploy.md`. Live since 2026-12-09:

- Dashboard: https://samarthansathi.krishcodes.dev (Vercel project `samarthan-sathi`)
- API: https://api.samarthansathi.krishcodes.dev, also https://samarthansathi-api.onrender.com
  (Render service `samarthansathi-api`)
- Database: Neon Free, Singapore, reset nightly by `.github/workflows/demo-reset.yml` (scheduled at 02:47 IST, backup 04:13; in practice 14:39 to 21:43 IST, and a scheduled run skips within 12 hours of a complete reset)

| Piece | Where | Config |
|---|---|---|
| API | Render Free web service, Singapore, one instance, at `https://api.samarthansathi.krishcodes.dev` (CNAME at Namecheap) | `render.yaml` (Blueprint), `backend/Dockerfile`: python:3.11-slim pinned by digest, the spaCy model baked in (its wheel pinned by sha256), setuptools and wheel removed, non-root user, one uvicorn worker on `$PORT`. The command runs `alembic upgrade head`, then uvicorn: migrations at startup because the free plan has no pre-deploy step, safe only with one instance. Health check `/health/live` (no database call). Deploys each push to `main` once CI passes |
| Database | Neon Free, Singapore, direct (unpooled) connection | `DATABASE_URL` set in the Render dashboard; the same URL as the secret `DEMO_DATABASE_URL` of the GitHub environment `demo` (main only) for the nightly reset |
| Dashboard | Vercel Hobby, at `https://samarthansathi.krishcodes.dev` (CNAME at Namecheap); the API is on the same site, so Phase 7's refresh cookie is first-party (ADR 0022) | `VITE_API_BASE_URL` = `https://api.samarthansathi.krishcodes.dev/api/v1` (Vercel env var, built in at build time); `frontend/vercel.json` rewrites every path to `index.html` |
| CI security checks | `.github/workflows/ci.yml → security`, `.gitleaks.toml` | pip-audit on both requirements files, `npm audit --omit=dev --audit-level=high`, gitleaks over the whole history and zizmor on the workflows. Every workflow's token is read-only, checkouts drop it, actions are pinned to commit SHAs and service images to digests (ADR 0035). semgrep, bandit, trivy and ZAP are run by hand at each audit (docs/security.md) |
| CI image check | `.github/workflows/ci.yml → docker` | Builds the image, runs it with `--memory 512m` against Postgres 18, seeds, runs `backend/scripts/smoke.sh`, then three waves of 6 simultaneous logins (`login_waves.sh`): fails above 450 MiB peak memory (cgroup `memory.peak`), on more than 5 MiB of growth from wave 1 to wave 3, or a peak of 420 MiB. Then holds `MAX_STREAMS` (100) streams open through a heartbeat (`stream_load.sh`), checks that one more gets 503, and fails on a peak of 420 MiB (measured locally: 392 MiB after the waves, 397 with every stream open). Checks verified TLS in the image (and on the runner, in the backend job) against a throwaway self-signed Postgres (`check_db_tls.py`); also brings up `docker-compose.yml`'s database |

## Known gaps

| Gap | Status |
|---|---|
| An unhandled error's traceback is logged twice: by the 500 handler and by uvicorn, because Starlette re-raises after the handler responds (both as JSON on stdout) | accepted (gameplan v1.4) |
| A corrected place that can't be resolved leaves the request without coordinates, so `/matches` is 400 for it; no way yet to set a location by hand | open |
| NLP much weaker on held-out messages than on dev (need type 55% vs 89%, urgency exact 31% vs 81%; docs/nlp.md); rules frozen until a new held-out set exists (ADR 0021); typos of more than one letter, and places outside the gazetteer get no coordinates offline | open: needs a new held-out set first (ADR 0021) |
| Cold starts: the free API sleeps after 15 idle minutes; waking took about 36 s from opening the dashboard to the queue, measured on 2026-12-11 (docs/deploy.md §9); the dashboard waits and retries (`connectBackend` in `useStore.ts`) | accepted |
| The nightly reset stops if the repository has no activity for 60 days (GitHub disables scheduled workflows in public repos); re-enable with `gh workflow enable demo-reset.yml` (docs/deploy.md) | accepted |
| Rate-limit counters are per process and reset on restart; the client address relies on Render's proxy chain staying three hops (measured, undocumented by Render; ADR 0023, recheck with docs/deploy.md §10) | accepted (one instance) |
| The demo passwords are published (landing page, docs/api.md), so anyone can sign in as the demo admin and edit providers and resources. That is the point of the demo: the writes are rate-limited and the nightly reset undoes them and ends every session | accepted (gameplan 7.2) |
| A role change or a disabled account takes effect at the user's next refresh, at most 15 minutes later: access tokens are trusted until they expire, with no database read (ADR 0027) | accepted |
| A rotated refresh token replayed within 30 s (`REFRESH_REUSE_GRACE`) gets a new pair instead of revoking the family, so a thief that fast isn't caught; it's what lets two tabs share one cookie (ADR 0027) | accepted |
| `GET /resources` and `GET /providers` are bounded (`limit`, at most 500), not paged; the resource and provider screens ask for 500, so rows past that wouldn't show (the demo holds 33 plus a day's rate-limited creates) | accepted |
| A request that was `in_progress` before migration 0004 and whose dispatches already cover its need stays `in_progress` until its next dispatch (which fulfils it) or a cancel; on the demo the nightly reset clears such rows | accepted |
| Writes from outside the API (the nightly reset, a script) send no live events: an open dashboard keeps showing the old cards until its next refetch (an event, a reconnect, or the tab becoming visible) (ADR 0028) | accepted |
| Live updates are in-process: with more than one API instance each would reach only its own streams; `LISTEN/NOTIFY` is the path then (ADR 0028) | accepted (one instance, ADR 0022) |
| During a deploy, dashboards whose stream is on the old instance miss the new instance's events for up to about 65 s: Render keeps the old instance 60 s after moving traffic, then sends SIGTERM, and uvicorn ends the streams after `--timeout-graceful-shutdown 5` (Dockerfile); the dashboards then reconnect and refetch. Each cancelled stream logs an ERROR traceback (ADR 0028 amendment) | accepted |
| A visible dashboard keeps its stream open, so it keeps the free API (and Neon) awake as long as it is visible; a hidden tab closes it | accepted |
| WhatsApp isn't part of the live demo. It was built and tested end to end on Meta's test number on 12 December 2026; Meta has since restricted the test account until a business is verified, and even before that only the 5 phones on the test number's list could use it, so there is no public WhatsApp link. A status message more than 24 hours after the reporter's last message fails at once (outside WhatsApp's reply window); the nightly reset keeps demo requests younger than that | accepted (ADR 0034) |
| "Sent" for a WhatsApp message means Meta accepted it; delivery and read receipts arrive as status updates and are ignored | accepted (ADR 0034) |
| The outbox's retry timers are in process: a restart or a sleeping instance holds a pending message until the next startup sweep, and one pending over 24 hours is dropped (failed) then (ADR 0032) | accepted (one instance) |
| A web reporter gets no message when their request changes; they check `/status/{code}` | accepted |
| The per-chat limit is counted in process, like the IP limits, and resets on restart | accepted (one instance) |
| An edited Telegram message isn't read: the bot answers it once, asking for the change as a new message, which a dispatcher then connects to the report by hand. An update whose message id was seen with another text (Telegram doesn't send these; an edit comes as `edited_message`) is logged and dropped: the first text stands | accepted (gameplan v1.22) |
| A redelivery is compared by its text only: the same `client_message_id` with the same text but other corrections returns the first request unchanged (the form gives changed corrections a new id) | accepted (ADR 0030) |
| A reference code is checked free by a read before the insert, so two requests drawing the same new code in the same instant would both pass and the second insert would fail with a 500 (its retry succeeds); about 1 in 10^12 per pair | accepted (`unused_code`) |

## Target

From `docs/gameplan.md` §8. This is the planned end state, not the current system.

```mermaid
flowchart LR
  subgraph Intake
    WEB["Public SOS page"]
    TG["Telegram bot"]
    WA["WhatsApp Cloud API"]
  end
  WEB --> IN
  TG --> IN
  WA --> IN
  IN["Intake service<br/>idempotent, rate-limited"] --> NLP["NLP pipeline<br/>rules + spaCy, measured"]
  NLP --> GEO["Geocoder<br/>gazetteer, then Nominatim in a threadpool"]
  NLP --> URG["Urgency scorer"]
  IN --> DB[("PostgreSQL (Neon)")]
  subgraph Console["Dispatcher console (React)"]
    Q["Live queue"]
    M["Matches + dispatch"]
    ADM["Admin: providers, resources, audit"]
  end
  Q --> API
  M --> API
  ADM --> API
  API["FastAPI<br/>JWT + RBAC"] --> MAT["Matching"]
  API --> DSP["Dispatch<br/>row locks"]
  API --> DB
  DSP --> DB
  API -- "SSE" --> Q
  DSP --> NOT["Notifier"]
  NOT --> TG
  NOT --> WA
```
