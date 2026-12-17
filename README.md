<img src="docs/brand/svg/readme-banner.svg" alt="SamarthanSathi: Clarity in crisis" width="100%">

SamarthanSathi turns a free-text SOS message from Mumbai into a structured request, scores how
urgent it is, and helps a dispatcher send the nearest supplies without two people promising the
same last units.

**Live demo: [samarthansathi.krishcodes.dev](https://samarthansathi.krishcodes.dev).** To try it, sign in from the landing page
with one of the demo accounts it shows (dispatcher or admin), or report a need on the web form or
to the Telegram bot, [@samarthansathi_bot](https://t.me/samarthansathi_bot), then watch it arrive
in the queue. The free server sleeps after 15 idle minutes, so the first visit waits while it
wakes: about 36 s from opening the dashboard to the queue, measured on 2026-12-11.

https://github.com/user-attachments/assets/9be64e6c-2a12-44ed-8df9-5322459b53aa

![The dispatcher dashboard in map view. On the left, seven open requests sorted most urgent first, each with its urgency (three U1 Critical, one U2 High, two U3 Medium, one U4 Low), need, place, age and how many units have been sent. On the right, a dark map of Mumbai with a pin per request labelled by its urgency and smaller box pins for the 33 resources.](docs/media/dashboard-map.webp)

## Engineering highlights

- **Dispatch can't oversell.** Each dispatch locks the request's row, then the resource's
  (`SELECT … FOR UPDATE`), in one order everywhere, so it can't deadlock. 20 simultaneous one-unit
  dispatches against 5 units give exactly 5 successes and 15 `409`s, in each of 5 rounds
  ([test](backend/tests/test_concurrency.py), [ADR 0004](docs/decisions/0004-pessimistic-row-locks-for-dispatch.md),
  [ADR 0024](docs/decisions/0024-dispatch-lock-order.md)).
- **A redelivered message is stored once.** Every channel goes through one intake service, and a
  unique (channel, message id) decides which delivery wins: 8 copies of one message at once make
  one request, one `201` and seven `200`s with the same request
  ([test](backend/tests/test_concurrency.py), [intake tests](backend/tests/test_intake.py),
  [ADR 0030](docs/decisions/0030-intake-idempotency-and-reference-codes.md)).
- **Messages to one reporter arrive in order and survive crashes.** Each reply is an outbox row,
  written in the same transaction as the change it reports and sent after the commit. One
  recipient's messages go one at a time in id order, retries included; a send that crashes is
  retried, and a restart sends whatever was left
  ([tests](backend/tests/test_outbox_order.py),
  [ADR 0032](docs/decisions/0032-outbound-messages-through-an-outbox.md)).
- **The NLP is measured on a held-out set.** The rules were tuned on 100 dev messages, then scored
  once on 42 held-out messages they had never seen, and the gap is reported below, not hidden
  ([docs/nlp.md](docs/nlp.md), [ADR 0021](docs/decisions/0021-ml-or-llm-tier.md)).

## What is deployed

```mermaid
flowchart LR
  B["Browser"] --> V["Vercel<br/>samarthansathi.krishcodes.dev<br/>React + TypeScript dashboard"]
  V -- "HTTPS, JSON, live updates (SSE)" --> R
  V -. "map tiles, signed-in staff only" .-> S["Stadia Maps tiles"]
  TG["Telegram bot"] -- "webhook, secret header" --> R
  WA["WhatsApp Cloud API<br/>tested on Meta's test number,<br/>not in the live demo"] -. "webhook, signed" .-> R
  subgraph Render["Render Free, Singapore: one Docker container"]
    R["api.samarthansathi.krishcodes.dev<br/>FastAPI + spaCy"] --> OB["Outbox sender<br/>in process, after commit"]
  end
  R -- "asyncpg, verified TLS" --> N[("Neon Free, Singapore<br/>PostgreSQL, incl. the outbox table")]
  OB -- "sendMessage" --> TG
  OB -. "Graph API" .-> WA
  R -. "places not in the local table" .-> O["OpenStreetMap Nominatim"]
  G["GitHub Actions<br/>CI on every PR; daily reset"] -. "migrate, truncate, reseed" .-> N
```

Both addresses are subdomains of one domain, so the login cookie stays first-party
([ADR 0022](docs/decisions/0022-deployment-shape.md)). Every public route that does work has a
per-IP rate limit ([ADR 0023](docs/decisions/0023-in-process-rate-limits.md)). The API sends
security headers on every response and allows only the dashboard's origin; the dashboard runs
under a strict Content-Security-Policy. The database connection is TLS with the certificate and
host name verified ([ADR 0029](docs/decisions/0029-verified-tls-to-the-database.md)).

## How it works

When a flood hits Mumbai, help requests arrive as free text: "need 50 blankets near Andheri
station, 20 families". Someone has to read each one, work out what is needed, where and how
urgently, find the nearest supply and send it. SamarthanSathi does the reading and ranking; a
dispatcher decides what to send.

1. **Intake.** A reporter types a message, on the report page or from the dashboard. The app
   first asks for a preview (nothing is stored) and shows what was understood. The reporter confirms or corrects it, then submits.
   A Telegram message is stored at once, with no preview, and the reply gives its reference code;
   later status changes arrive in the chat. WhatsApp works the same way: it was built and tested
   end to end on Meta's test number on 12 December 2026, but Meta has since restricted the test
   account until a business is verified, so it isn't part of the live demo.
2. **NLP.** Keyword rules, regular expressions and spaCy entity recognition pick out the need type,
   quantity, place and phone number, and flag messages that aren't requests (questions, thanks,
   offers of help). Places resolve against a table of Mumbai landmarks, then OpenStreetMap.
3. **Urgency.** Rules score U1 to U5 from the need type and danger signs in English, Hindi and
   Hinglish, ignoring negated, past or forecast mentions. Every request is at least U3, and at most
   U4 when the sender says it can wait. Every score comes with its reasons.
4. **Queue.** Open requests are listed most urgent first, each with "n of m sent".
5. **Matching.** For a request, resources of the same type within 60 km are ranked by distance
   and stock against the remaining need. The more urgent the request, the more distance counts
   (U1 weighs distance 80%, U5 20%). Archived and empty resources are skipped in the query.
6. **Dispatch.** A request can take several dispatches. Each locks the request's row, then the
   resource's (`SELECT … FOR UPDATE`), checks the stock and records the dispatch in one
   transaction, so two dispatchers can't hand out the same units
   ([ADR 0004](docs/decisions/0004-pessimistic-row-locks-for-dispatch.md),
   [ADR 0024](docs/decisions/0024-dispatch-lock-order.md)).
7. **Lifecycle.** A request moves new → in progress → fulfilled → closed, or is cancelled with a
   reason or marked as a duplicate of an open request. It becomes fulfilled by itself once the
   dispatches cover what was asked; a dispatcher can correct the quantity. Each request has a
   detail page with its dispatch history and a timeline of every change, from an audit table
   written in the same transaction ([ADR 0025](docs/decisions/0025-request-lifecycle-and-audit.md)).
8. **Resources.** An admin screen lists, adds and edits resources and providers. Stock moves
   only by "+ add / − remove" with a reason, never "set to", under the same row lock as dispatch;
   resources are archived, never deleted, so history stays
   ([ADR 0026](docs/decisions/0026-derived-availability-stock-deltas-archive.md)).
9. **Live queue.** Dashboards update while you watch: a new request or another dispatcher's change
   shows up within a second, without a reload, over Server-Sent Events. Events say only what
   changed, never the message, and the browser refetches it through the normal routes. A hidden
   tab closes its stream, so a forgotten tab doesn't keep the free server awake
   ([ADR 0028](docs/decisions/0028-live-updates-in-process-sse.md)).

## How well the NLP does

Measured on labelled messages with an offline harness ([docs/nlp.md](docs/nlp.md)). The headline
is **42 held-out messages** the rules were never tuned on, scored once. The 100 dev messages are
the ones the rules were tuned on, shown for comparison.

| Metric | Held-out (42) | Dev (100) |
|---|---|---|
| Critical misses (a U1/U2 message scored U4/U5; lower is better) | 2/30 (7%) | 0/50 (0%) |
| Emergency recall (a U1/U2 message scored U1/U2) | 18/30 (60%) | 44/50 (88%) |
| Urgency within ±1 level | 31/42 (74%) | 96/100 (96%) |
| Urgency exact | 13/42 (31%) | 81/100 (81%) |
| Need type accuracy (requests) | 17/31 (55%) | 80/90 (89%) |
| Quantity exact (requests) | 27/31 (87%) | 86/90 (96%) |
| Non-request recall | 4/11 (36%) | 10/10 (100%) |

Before the rules were tuned, the held-out set had 21/30 critical misses (70%).

**Limitations.** The gap between dev and held-out is overfitting. Every keyword came from reading
dev errors, and a keyword list only knows the words it was given. The untuned pipeline scored
about the same on both sets. 80 of the 100 dev messages were drafted by Claude, and they are
cleaner than real messages. The held-out set is small (one message moves emergency recall by 3
points) and came from one author. The rules are now **frozen**: the test set has been used, so
any further change needs a new held-out set first
([ADR 0021](docs/decisions/0021-ml-or-llm-tier.md)).

The place-matching bug fixes ([docs/nlp.md](docs/nlp.md#bug-fixes-after-the-freeze)) came after
the held-out set was scored, and it wasn't scored again.

## The concurrency test

[`backend/tests/test_concurrency.py`](backend/tests/test_concurrency.py) fires 20 simultaneous
one-unit dispatches at a resource holding 5 units, over separate PostgreSQL connections, in 5
rounds. Every round gives exactly 5 successes and 15 `409 Conflict` responses, and leaves the
stock at 0 with 5 dispatch records: the row lock never oversells.

The same file races the other writes against dispatch, 5 rounds each: several resources filling
one request (it becomes fulfilled exactly once), dispatches against a cancel or an archive (none
lands after it commits), crossed dispatches between two requests and two resources (no deadlock),
two requests marked duplicates of each other at once (never both), restocks and write-offs
against dispatches (no lost update), and quantity corrections against dispatches (fulfilled
exactly when the need is met). Each test fails if its lock is removed.

## Run it locally

Needs Python 3.11, Node 24 (`frontend/.nvmrc`), PostgreSQL and `make`. Without a local
PostgreSQL, `docker compose up -d` starts one (`docker-compose.yml`).

```bash
git clone https://github.com/krishcodes-dev/SamarthanSathi.git && cd SamarthanSathi
make setup-backend      # backend/.venv and requirements, including the spaCy model
make setup-frontend     # npm ci
cp backend/.env.example backend/.env   # then set DATABASE_URL for your PostgreSQL
make db-reset           # create samarthansathi_dev and _test, migrate, seed 33 demo resources
make dev-backend        # API on http://localhost:8000
make dev-frontend       # dashboard on http://localhost:5173/dashboard
```

`make test` runs pytest (on `samarthansathi_test`). In `frontend/`, `npm test` runs Vitest.
`make lint` runs ruff, eslint and tsc, and `make eval` scores the NLP. CI runs all of them, plus a
Docker build with a smoke test, on every pull request.

## Limitations

- **Cold starts.** The free API sleeps after 15 idle minutes; waking it took about 36 s when
  measured (2026-12-11).
- **Demo accounts are public.** Anyone can report a need; the dashboard needs a sign-in, and the
  landing page shows a dispatcher and an admin account to use. The writes are rate-limited, and
  the daily reset undoes them and ends every session.
- **WhatsApp isn't in the live demo.** It was tested end to end on Meta's test number on
  12 December 2026; Meta has since restricted the test account until a business is verified.
- **Mumbai only.** The landmark table, the seed resources and the place rules are all Mumbai.
- **Rules-based NLP.** It is explainable, but weak on phrasings it hasn't seen (see the numbers
  above). An ML or LLM tier is planned, behind a new held-out set.
- **Demo data resets once a day.** Requests, dispatches and audit events are deleted, and the 33
  demo resources and their providers restored. The queue then starts with a few sample reports
  (six invented messages, scored by the same rules as any other; ADR 0039). GitHub sometimes runs the schedule late, so the hour varies.
- Further known gaps are listed in [docs/architecture.md](docs/architecture.md#known-gaps).

## Docs

- [docs/architecture.md](docs/architecture.md): the system as it is, known gaps, target
- [docs/api.md](docs/api.md): HTTP API reference
- [docs/nlp.md](docs/nlp.md): how the NLP is measured, and the results
- [docs/deploy.md](docs/deploy.md): deployment runbook
- [docs/security.md](docs/security.md): threat model and the controls, with their tests
- [docs/privacy.md](docs/privacy.md): what is stored about reporters, who sees it, how long it is kept
- [docs/decisions/](docs/decisions/): architecture decision records
- [docs/gameplan.md](docs/gameplan.md): the rebuild plan, phase by phase

Stack: FastAPI, async SQLAlchemy 2.0, Pydantic v2, Alembic, spaCy 3.7, PostgreSQL · React 18,
TypeScript, Vite, Zustand, Tailwind CSS.
