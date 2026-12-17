# SamarthanSathi — Gameplan

> **Source of truth for the rebuild.** Krish maintains it after each review in chat.
> **Claude Code: this file is read-only. Never edit it.** If something here conflicts with the code, write it under "Gameplan conflicts" in your phase report.
>
> Version 1.27 · 2026-12-17 (Phase 9 complete except the interview drill, 9.4)

---

## 1. Goal

Turn the February hackathon prototype into a complete, deployed crisis-response product. It should be honest about what it does, and Krish should be able to defend every line of it in an interview.

**"Finished" means:**

- **Citizens** can report a need through a public web page, Telegram or WhatsApp. They get a reference code and status updates.
- **Dispatchers** log in and see a live queue sorted by urgency. For each request they get explainable resource matches and can dispatch without double-booking, including several partial dispatches until the request is fulfilled.
- **Admins** manage providers and resources.
- It runs on PostgreSQL with migrations, a real test suite and CI, and it's deployed with a live link.
- NLP quality is measured on a labelled test set, and the README has honest numbers.

**Starting point:** commit `516bd31` (Feb 2026, 8 commits). It runs only on SQLite. The full findings are in `.reports/INVESTIGATION_REPORT.md` and `.reports/PROJECT_AUDIT.md`, which are local only and not in git.

---

## 2. Decisions

| ID | Decision | Why |
|---|---|---|
| D1 | **PostgreSQL only.** Native `UUID` and `JSONB`, with no SQLite-compatible types. Local dev uses Homebrew Postgres; CI uses a Postgres service container. | The "portable" types directly caused 2 of the 5 Postgres-specific blockers (the FK type mismatch and the `GUID` multi-row insert failure), and storing urgency inside JSON pushed the queue sort into a SQLite-only function. The dispatch lock only works on Postgres. |
| D2 | **Schema changes only through Alembic migrations.** No `create_all` at startup. | Makes the schema reproducible. The current `.gitignore` even hides migrations. |
| D3 | **Anything we filter or sort on is a real indexed column** (`urgency_score`, `urgency_level`, `need_type`, `latitude`, `longitude`), not a key inside JSON. JSON stays only for explanation payloads. | The queue sort currently depends on a SQLite-only function. |
| D4 | **Dispatch concurrency: keep pessimistic row locks** (`SELECT … FOR UPDATE` with the quantity predicate). Revisited in Phase 6A (ADR 0024), now that dispatch also updates the request: request rows are locked first, then the resource, on every path. | Proven correct on Postgres: with stock 5 and 20 concurrent requests, exactly 5 succeeded. The alternative (atomic `UPDATE … RETURNING`) is recorded in the ADR. |
| D5 | **NLP is test-set-driven.** Build a labelled set first, measure, then fix the rules. ML or an LLM only if the numbers justify it; decided after Phase 4. | Without measurement every fix is guesswork. It also gives honest resume numbers. |
| D6 | **Scope is the full product** in section 1. Anything that costs money is flagged and has a free path (section 4). | Krish's call. |
| D7 | **Intake channels:** public web page, Telegram (free) and WhatsApp Cloud API on Meta's free test number. **SMS is dropped.** | An individual can't do two-way SMS with Indian numbers (section 4). |
| D8 | **Hosting:** Render (backend), Neon (Postgres) and Vercel (frontend), all on free tiers to start. The dashboard is at `samarthansathi.krishcodes.dev` and the API at `api.samarthansathi.krishcodes.dev`; DNS is at Namecheap. | Costs ₹0. The limits are in section 4. Both on krishcodes.dev keeps them same-site, so Phase 7's refresh cookie isn't a third-party cookie (ADR 0022). |
| D9 | **Audit reports and per-phase reports live in `.reports/`**, which is gitignored. | They list interview weak spots, so they don't belong in a public repo. |
| D10 | **Ship early:** a resume-ready v1 goes live after Phase 5, and the product features come after that. | The job search is active, so a live link sooner is worth more than a complete product later. |
| D11 | **Simplify before extending.** Every magic number either becomes a named constant with a one-line reason (and a test) or is removed. | The code has to be explainable in interviews, and the report flags parts that read as agent-generated. |

---

## 3. Open decisions

| ID | Question | Recommendation | Decide by |
|---|---|---|---|
| O1 | Convert the frontend to TypeScript, with API types generated from FastAPI's OpenAPI schema? | **Decided: yes.** Done in Phase 3B (ADR 0016). | Done |
| O2 | How should live updates fan out: in-process pub/sub, or Postgres `LISTEN/NOTIFY`? | **Decided: in-process pub/sub** (ADR 0028). `LISTEN/NOTIFY`, which needs a direct (non-pooled) Neon connection, if there is ever more than one instance. | Done |
| O3 | The 8 old commits are authored as `ethancodes-6969 <college email>`; from Phase 0 on, commits are `Krish Sanghavi <personal gmail>` (repo-local config). | Add **both** emails to the krishcodes-dev GitHub account. Add a `.mailmap` in Phase 1 so `git log` and `git shortlog` show one name. No history rewrite. | Before pushing Phase 0 |
| O4 | What happens to the 33 hand-made Mumbai resources? | Keep them as demo data in an idempotent seed command, and add providers in Phase 6. | Phase 1 |

---

## 4. Money

Checked 2026-12-08. **Everything in Phases 0–9 can be done for ₹0.** The paid items are optional.

| Item | Free path | When it costs money |
|---|---|---|
| Backend hosting | **Render Free:** 512 MB RAM. Spins down after 15 min idle and takes about a minute to wake up. | **Render Starter, $7/month:** always on. Only worth it once the WhatsApp/Telegram webhooks are live, because a sleeping server makes webhook deliveries time out and retry. |
| Database | **Neon Free:** 1 GB storage, 100 compute-hours a month, scales to zero, no card needed. Don't use Render's free Postgres; it expires after 30 days. 100 compute-hours is about 400 hours at the smallest size, so nothing may keep the database awake around the clock: no uptime pinger, and Render's health check (every few seconds while the API is up) uses a route that doesn't touch the database. | Only above the free limits. |
| Frontend | Vercel Hobby. | — |
| Domain | Two subdomains of krishcodes.dev (registered at Namecheap), which you already own. Render's Hobby workspace includes 2 custom domains; the API uses 1. | Each Render custom domain beyond the 2 included costs $0.25 a month. |
| Geocoding | OSM Nominatim. Free, at most 1 request per second, with an identifying user agent. | Heavy use would need a paid geocoder. |
| Telegram bot | Free. | — |
| WhatsApp | **Meta Cloud API test number:** free, but only up to 5 allow-listed phone numbers can use it. Inbound messages are always free. | **Going live with a real number** needs Meta business verification and a payment method on file. Each number gets 1,000 free service (reply) messages a month, and every reply after that is charged (since 1 Oct 2026). Recruiters can't message the test number, so the public demo will be a screen recording. |
| SMS | **Not possible.** Twilio and Plivo can't receive SMS from Indian numbers, and Indian SMS needs DLT registration, which only India-registered businesses can do. | Dropped (D7). |
| LLM extraction | Only if chosen after Phase 4. | A per-message API cost. |

---

## 5. How we work

- **One phase per session.** Claude Code does one phase per session, or one step of a large phase, from a prompt reviewed in chat.
- **Git workflow:** one branch per phase (`phase-N/<slug>`), Conventional Commits, one PR per phase. A large phase may be split into sessions, each with its own branch and PR (as Phase 3 is). Krish reviews and merges with a **merge commit or rebase, never squash**, so the step-by-step history stays visible.
- **Pushing:** Claude Code pushes, opens PRs or merges only when the session prompt says so. Before a branch is first pushed, it may be tidied with fixup rebases so that every commit passes its tests. Once pushed, its history is never rewritten.
- **Docs reference code by file and function name, not line numbers.** Line numbers go stale after every change.
- **No AI attribution anywhere.** No `Co-Authored-By` lines and no "Generated with…" in commits, PRs or files. The repo goes on job applications.
- **Reports:** at the end of each session, Claude Code writes `.reports/phase-N.md` covering what changed, the commits, verification output, deviations and questions. Krish pastes it into chat, we review it, and Krish updates the decision log here.
- **Gameplan updates:** Claude Code may apply a change to this file only when the prompt contains the exact patch and the expected sha256 of the result. Otherwise it never edits this file.
- **Decisions:** any design decision Claude Code makes gets an ADR in `docs/decisions/`.
- **Definition of done for every step:**
  - new logic has tests (from Phase 2 on)
  - touched files pass format and lint
  - CI is green (from Phase 2 on)
  - `docs/api.md` and `docs/architecture.md` are updated when the contract or structure changes
  - the report is written
- **Explain-back:** each report ends with 5 explain-back questions. They are the syllabus for a short plain-language lesson in the review chat, where Krish learns the phase's key ideas and says each one back in his own words. Anything that can't be explained simply gets simplified or documented.

---

## 6. Phases

Estimates cover Claude Code time plus review.

### Phase 0 — Setup (1–2 h)

**Goal:** hygiene, tooling and docs in place, with no behaviour change.

| Step | What |
|---|---|
| 0.1 | Commit this gameplan. Move the reports to `.reports/` (ignored). Fix `.gitignore`: track `alembic/versions`, narrow the generic `lib/` rule, ignore tool caches. |
| 0.2 | Tooling: ruff + ruff format config, prettier, `.editorconfig`, pre-commit (formatters, hygiene hooks, detect-secrets), root `Makefile`. |
| 0.3 | One formatting-only commit, shown to be behaviour-neutral by smoke runs before and after. |
| 0.4 | Docs: `CLAUDE.md`, `docs/architecture.md` (current and target), `docs/api.md`, ADRs for D1–D11, and a short, honest root `README.md`. |

**Exit:** PR merged, and pre-commit passes on all files.

### Phase 1 — Runs on Postgres (4–5 h)

**Goal:** a fresh clone runs on Postgres with one documented sequence of commands.

| Step | What |
|---|---|
| 1.1 | Requirements: add `asyncpg`, install the spaCy model from the pinned wheel URL (and fix `render-build.sh`), move dev/test packages into `requirements-dev.txt`. |
| 1.2 | Config: fix `.env.example` (`CORS_ORIGINS` as a JSON list, `DEBUG=false`), make `DEBUG` default to false, and stop settings crashing on import in tests. |
| 1.3 | One UUID type: Postgres `UUID(as_uuid=True)` everywhere, including the feedback FKs. Remove the `GUID` decorator and `UUID_STR`. |
| 1.4 | Real columns on `crisis_requests`: `urgency_score`, `urgency_level`, `need_type`, `latitude`, `longitude`, written on submit and indexed where a query uses them (the queue uses a composite index whose sort directions match its `ORDER BY`). The queue sorts by column, and the `json_extract` block is deleted. Remove the duplicate status index. Add CHECK constraints (`quantity_available >= 0`, `dispatched_quantity > 0`). |
| 1.5 | An Alembic baseline migration generated from the models. Remove `create_all` from startup. Make targets `db-create`, `db-migrate`, `db-seed`. The seed becomes idempotent (upsert on a stable key). |
| 1.6 | A `docker-compose.yml` with Postgres, for anyone without a local Postgres and to match CI. |
| 1.7 | Repo housekeeping from the Phase 0 review: `.nvmrc` (Node 24) and `"engines": {"node": ">=20.19"}` in `frontend/package.json`; a `.mailmap` mapping the old author to `Krish Sanghavi`; make sure no `.gitignore` under `.github/` can hide `.github/workflows/` (needed in Phase 2). |

**Exit:** on a fresh database, migrate → seed → boot works, and preview, submit, queue, matches, dispatch and feedback all succeed on Postgres. `alembic check` is clean.

### Phase 2 — Safety net (5–6 h)

**Goal:** tests that would have caught every bug in the reports.

| Step | What |
|---|---|
| 2.1 | pytest infrastructure: a Postgres test database, per-test transaction rollback, httpx ASGI client fixtures and factories. |
| 2.2 | Unit tests: haversine (fix the import), matching (weight profiles, partial ratio, the edge cases in report §6.4), urgency (the 12 cases from the old script, parametrised). Known-wrong outputs are marked `xfail` with a reason. Don't change expected values to hide bugs. |
| 2.3 | API tests: the full flow; the 404/409/422 paths; negative/zero quantity and the two-location message, both `xfail` until Phase 3. |
| 2.4 | Concurrency test: N concurrent dispatches against stock S, and exactly S succeed. |
| 2.5 | Delete the print scripts in the `backend/` root once their cases have moved into tests. |
| 2.6 | CI on GitHub Actions: a Postgres service, pytest with a coverage report, a ruff format check and the frontend build. |

**Exit:** CI is green on the PR, and every `xfail` is listed in the report.

### Phase 3 — Correctness and cleanup (6–8 h, plus 4–6 h if O1 is yes)

**Goal:** no known bugs, no dead code, and lint gates switched on.

Run as sessions, each with its own branch and PR: **3A** backend (the ruff part of 3.9 first, then 3.1–3.6), **3B** frontend (3.7, 3.8), **3C** the eslint gate (may fold into 3B).

| Step | What |
|---|---|
| 3.1 | Dependency upgrades for the packages with advisories (fastapi/starlette, python-multipart, geopy, python-dotenv, pytest; `npm audit` fixes), now protected by tests. |
| 3.2 | Input validation: `quantity > 0`, bounds on `top_n` and `limit`, 404 for feedback on an unknown request, 404 for dispatch to an unknown resource (409 stays for insufficient stock), real error codes (no more 201 on failure), and one consistent error shape. |
| 3.3 | Fix the `location_alternatives` crash. Resolve location once per request. Move Nominatim off the event loop (threadpool) with a bounded cache, and add a setting that turns off external geocoding. |
| 3.4 | Matching: skip resources with quantity ≤ 0 or status UNAVAILABLE, add one radius cap that keeps matches inside the city region (the distance weight already ranks nearby resources first at high urgency), make tie-breaks deterministic, and compute haversine once. |
| 3.5 | Load one spaCy model instance. Make the health checks real. No tracebacks leaking in errors. Log structured output to stdout only, and wire up `log_dispatch`. |
| 3.6 | Remove dead and debug code (the low-severity items in report §11): `direct-check`, the shadowed preview stub, the duplicate health router, and the unused validator, schemas and columns. |
| 3.7 | Frontend contract: fix the dispatcher feedback route and the urgency-level comparisons, pass `suggestedQuantity`, refresh after a dispatch, and limit correction options to real resource types. Corrections sent on submit are applied and stored; they become labelled data for Phase 4. |
| 3.8 | TypeScript migration plus generated API types (O1: yes). |
| 3.9 | Lint gates: ruff check and eslint clean, and both added to pre-commit and CI. The Phase 2 `xfail`s now pass. Baseline from Phase 0: 228 ruff findings (183 auto-fixable) and 9 eslint problems. Apply the safe auto-fixes in their own commit with tests green. The 9 NLP `xfail`s (marked Phase 4.4) stay until Phase 4. **Add `UP042` to ruff's ignore list with a comment:** moving `str, Enum` to `StrEnum` changes what `str()` and f-strings return for enums that are stored in the database and sent to the frontend. |

**Exit:** the only `xfail`s left are the NLP ones marked Phase 4.4, and ruff and eslint are clean in CI.

### Phase 4 — NLP, measured (7–9 h)

**Goal:** honest numbers, and the worst failures fixed.

Run as sessions: **4A** builds the guide, the dataset format, the dev candidates and the eval harness, with no NLP changes. **Krish** then labels the dev set and writes the test set. **4B** records the dev baseline and makes the 4.4 fixes. **4C** scores the test set (4.5) on both the baseline commit and the final commit, so the test set is opened only once, at the end.

**The test set is sealed.** It is written by humans only (Krish and friends), never drafted or read by Claude Code, kept outside the repo until 4.5, and its sha256 is recorded in this file before anything is scored.

**Test set fingerprint:** sha256 `39794bbe0a1231f464045906c12c9b68e0336adcd86770eabae58ca06644a582` · 50 messages · written and labelled by Krish · kept outside the repo, read-only. Any other hash means the file changed, and it must not be scored.

**The test set is spent.** It was scored once in 4C and is now committed as `backend/eval/data/test.csv`. It can't measure any later NLP change. test-001…008 duplicate dev-001…008, so the headline numbers use the other 42 messages. The NLP rules are frozen until a new held-out set exists (ADR 0021).

| Step | What |
|---|---|
| 4.1 | Labelling guide (`docs/nlp-labelling.md`): definitions of need types, quantity vs affected count, location, and a U1–U5 rubric with examples. |
| 4.2 | Labelled dataset (`backend/eval/data/`), about 150 messages: clean English, Hinglish, typos, multiple needs, vague quantities, no location, negation ("not bleeding"), non-requests and understatement. Split into a dev set (~100) and a **frozen test set (~50)** that is scored only at the end. **Krish labels urgency himself.** Record where each message came from. Reporter corrections stored since Phase 3B (`reporter_corrections`) are a source of labelled examples. |
| 4.3 | `make eval` (scoring rules fixed in ADR 0018 before any label existed): need-type accuracy and macro-F1; location hit rate (right landmark, or within 1 km); quantity exact match; urgency exact and within ±1 level; and **critical-miss rate** (true U1/U2 predicted as U4/U5). Record the dev baseline in 4B. The test baseline is computed in 4C by scoring the baseline commit. |
| 4.4 | Fixes driven by dev-set errors: token or word-boundary matching (no substrings), a negation window, the semantic fallback when no keyword matches, gazetteer-first location with Hinglish postpositions ("mein", "ke paas"), Hinglish quantities ("20 logon"), multi-need extraction, and simpler urgency constants (remove anything the eval doesn't justify). |
| 4.5 | Final score on the frozen test set, after checking its sha256 against this file. Results go in `docs/nlp.md` (before/after, known limitations), with a metrics-only JSON (no message text) committed for the baseline and the final score. Then decide in a new ADR whether an ML/LLM tier is worth it. |

**Exit:** before/after numbers on the test set, including the critical-miss rate, and zero `xfail`s.

### Phase 5 — Ship v1 (4–5 h) → **resume-ready milestone**

Run as sessions: **5A** builds the image, the deploy config and demo safety, with no accounts needed. **Krish** then deploys by following `docs/deploy.md`, one step at a time in the review chat. **5B** checks the live service (smoke flow, cold start, the proxy-header check), handles cold starts in the dashboard, polishes the UI and writes the README (5.4). The resume bullets (5.5) are drafted in the review chat. After v1 the build pauses for interview preparation.

| Step | What |
|---|---|
| 5.1 | A slim Dockerfile with the model baked in and a single uvicorn worker. Check that memory stays under 512 MB. Run `docker compose up` once to verify `docker-compose.yml`, which CI doesn't use. |
| 5.2 | Deploy: Neon (migrate and seed), Render (health check on `/health`), Vercel (`VITE_API_BASE_URL`, SPA rewrite), and the subdomain. |
| 5.3 | Demo safety until auth exists: rate limiting on writes, a scheduled demo-data reset (GitHub Actions cron), and a "public demo, resets nightly" banner. |
| 5.4 | README: the problem, live link, GIF, architecture diagram, how it works, the measured NLP numbers (the 42 held-out messages, with the dev numbers and the limitations beside them), the concurrency test, setup steps and honest limitations. |
| 5.5 | Resume bullets drafted from measured numbers only. Before they go on the resume, an interview-practice session in the review chat covers every bullet. |

**Exit:** the live link works from a cold start, and every README link is checked.

### Phase 6 — Request lifecycle and resources (7–9 h)

Run as sessions: **6A** the request lifecycle, several dispatches per request, the lock order and the audit table (6.1–6.3, and 6.5 for dispatches and status changes). **6B** providers, resource management, the dispatcher's quantity correction and audit for resource edits (6.4 and the rest of 6.5). **6C** the screens (6.6).

| Step | What |
|---|---|
| 6.1 | Lifecycle state machine: NEW → IN_PROGRESS → FULFILLED → CLOSED, plus CANCELLED and DUPLICATE. The allowed transitions live in one function, with tests. If the queue's status filter changes, change the partial queue index's predicate in the same migration and re-run `EXPLAIN` to prove the index is still used. |
| 6.2 | Several dispatches per request; requested vs fulfilled quantity; a request becomes FULFILLED automatically when its need is met; the remaining need is shown in matches. |
| 6.3 | Dispatch locks the request row and the resource row in a fixed order, so it can't deadlock. Revisit D4 in an ADR and extend the concurrency tests. |
| 6.4 | A providers table; resource CRUD API (create, update, archive); availability derived from stock. |
| 6.5 | An audit events table (who, what, when) for dispatches, status changes and resource edits. The actor gets filled in during Phase 7. |
| 6.6 | Frontend: request detail with dispatch history, close/cancel actions, and admin screens for resources. |

**Exit:** a request can go from NEW to CLOSED through several partial dispatches, and all of it is tested.

### Phase 7 — Auth, roles, live queue (6–8 h)

Run as sessions: **7A** accounts, roles, login and the frontend's sign-in, so the live site keeps working from the moment writes need a login (7.1, 7.2 and the sign-in part of 7.5). **7B** the live queue over SSE and the hardening (7.3, 7.4). **7C** role-based screens and the admin audit view (the rest of 7.5).

| Step | What |
|---|---|
| 7.1 | Users and roles (admin, dispatcher); argon2 password hashing; a JWT access token plus a refresh token in an httpOnly cookie; an RBAC dependency on every non-public route. |
| 7.2 | Seeded demo accounts, shown on the landing page. The nightly reset keeps working. |
| 7.3 | Live queue over Server-Sent Events (O2 decided in an ADR), with reconnect handling in the frontend. |
| 7.4 | Per-IP rate limiting on the remaining public endpoints (the write routes have it since 5A), security headers, verified TLS to the database (`verify-full`), and CORS locked to the deployed origin. |
| 7.5 | Frontend: login, protected routes, role-based UI and an audit view for admins. |

**Exit:** unauthenticated writes are rejected (tested), and two browsers see new requests appear live.

### Phase 8 — Intake channels (9–12 h)

Run as sessions: **8A** the intake service, reference codes, the public SOS page with its status lookup, and phone masking (8.1, 8.2 and the masking in 8.6), with no accounts needed. **Krish** then creates the Telegram bot. **8B** outbound messages and the Telegram bot (8.3, 8.5 and the per-sender limits in 8.6). **Krish** then sets up Meta's WhatsApp test number. **8C** WhatsApp and the demo recording (8.4, 8.7).

| Step | What |
|---|---|
| 8.1 | A channel-agnostic intake service. An inbound message (channel, external id, sender, text) is idempotent on (channel, external id), runs through the same pipeline, and creates a request with a short reference code. |
| 8.2 | A public citizen SOS page (no login): describe the need, confirm, get a reference code. A status lookup by reference code shows the status only, no personal data. |
| 8.3 | Telegram bot (webhook with a secret-token check): a report returns a reference code, and the reporter gets status updates on dispatch and fulfilment. |
| 8.4 | WhatsApp Cloud API on the test number: webhook verification, an `X-Hub-Signature-256` check, a 200 only once the message is stored (Meta retries anything else, so a cold start delays a message but never loses it), idempotency on the message id, replies within the 24-hour window, and status updates. |
| 8.5 | A notifier interface (`send(channel, to, text)`), so dispatches and status changes notify the reporter on whichever channel they used. |
| 8.6 | Abuse and privacy: per-sender rate limits, phone numbers masked by the API in every response (the demo's passwords are public, so masking only on screen protects nothing), and a note on data retention. |
| 8.7 | Demo: a screen recording of the WhatsApp and Telegram flows for the README, since recruiters can't use the test number. |

**Exit:** a message on each channel creates exactly one request (retries are tested), and the reporter receives the dispatch update.

### Phase 9 — Security, redesign, final polish and interview readiness (14–20 h)

Run as sessions: **9A** a security audit and its fixes (9.5). **9B** the design foundation, branding and the public pages (9.6). **9C** the dispatcher workspace with the map (9.7). **9D** resources, admin and a polish pass (9.8). **Krish** then records the demo video (8.7), and **9E** writes README v2 and the final docs pass (9.1, 9.2). The interview drill (9.4) closes the build.

| Step | What |
|---|---|
| 9.1 | Final docs pass: architecture, API, ADR index and `docs/nlp.md`. |
| 9.2 | README v2 with the channel demo video, and updated resume bullets. |
| 9.3 | Optional: a load test on dispatch (e.g. Locust) for a measured concurrency/latency number. |
| 9.4 | Interview drill: Claude Code quizzes Krish on the report's hotspots and every ADR. |
| 9.5 | Security audit: a threat model of the real attack surface (published demo passwords, two webhooks, tokens, masking), the standard scanners (dependencies, static analysis, the image, secrets, CI workflows, a passive web scan of a local build), fixes with tests, and a public `SECURITY.md`. |
| 9.6 | Design foundation and branding, dark only: tokens, self-hosted type, an accessible dialog and the shared app frame; a logo mark, favicon and social image; the landing, report and status pages. |
| 9.7 | Dispatcher workspace: queue and detail side by side on desktop, a map of requests and resources from their stored coordinates, the mobile flow, matches and dispatch. The held feedback form survives every refresh. |
| 9.8 | Resources, providers and the audit log redesigned; a final polish pass; responsive, keyboard and contrast checks from 320 to 1440 px. |

**Totals:** v1 (Phases 0–5) takes 27–35 h. The full product (Phases 0–9) takes 52–68 h, plus 4–6 h if O1 is yes.

---

## 7. Out of scope (unless we decide otherwise)

- SMS intake (D7).
- Cities other than Mumbai. The gazetteer is designed so a city table can be added later.
- Learning from feedback automatically. Corrections are stored and used as labelled data only.
- An ML or LLM tier, until after v1 (ADR 0021): first a new held-out test set written by people who haven't seen the rules, then an offline experiment with an escalate-only LLM second opinion on urgency.
- A native mobile app.
- Payments.

---

## 8. Target architecture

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

---

## 9. Decision log

| Date | Change | Notes |
|---|---|---|
| 2026-12-08 | Gameplan v1 created from the investigation report and the October audit | Full-product scope; Postgres only; test-set-first NLP; no fixed date |
| 2026-12-08 | Phase 0 reviewed and approved (15 commits; smoke flow identical before and after; pre-commit green) | Gameplan v1.1 |
| 2026-12-08 | D1 wording corrected: 2 of the 5 Postgres-specific blockers came from the portable types | From Phase 0's gameplan conflicts |
| 2026-12-08 | Prettier keeps `tabWidth: 4` | Matches 19 of 23 existing files; avoids another reformat. Revisit only if O1 (TypeScript) brings a full rewrite. |
| 2026-12-08 | The prettier pre-commit hook keeps using `frontend/node_modules` | Same pinned version as the scripts; CI checks formatting too from Phase 2. Requires `make setup-frontend` before committing frontend files (documented in CLAUDE.md). |
| 2026-12-08 | Node pinned through `.nvmrc` (24) and `engines >=20.19` | Phase 1.7 |
| 2026-12-08 | `UP042` ignored, safe ruff auto-fixes in their own commit | Phase 3.9 |
| 2026-12-08 | OpenAPI description whitespace change from ruff format accepted | No functional effect |
| 2026-12-08 | Merge strategy: merge commit or rebase, never squash; docs cite functions, not line numbers | Section 5 |
| 2026-12-08 | Phase 1 reviewed and approved, with fixups before merge | Gameplan v1.2 |
| 2026-12-08 | Seed keeps resetting stock to the seed values (upsert) | It's demo data; the nightly reset needs exactly this |
| 2026-12-08 | Enums stored by value (`in_progress`), the same as the API | Changed in the unmerged, never-deployed 0001 baseline, so no data migration |
| 2026-12-08 | Queue index sort directions must match `ORDER BY urgency_score DESC, created_at ASC`; proven with `EXPLAIN` | A plain ascending composite can't serve a mixed-direction sort |
| 2026-12-08 | All timestamps are `timestamptz`, including the feedback tables | Fixed in the 0001 baseline |
| 2026-12-08 | `run_dev.sh` deleted in the Phase 1 fixups | It documented the old SQLite flow |
| 2026-12-08 | docker-compose and CI both use `postgres:18-alpine` (major version only) | Patch releases are bug fixes; CI is the first real container run |
| 2026-12-08 | Phase 2: tests for known bugs assert the intended behaviour (e.g. 422) and are `xfail(strict=True)` | They start failing loudly once the fix lands, which forces removing the marker |
| 2026-12-08 | Gameplan changes reach Claude Code as an exact patch plus a hash | Section 5 |
| 2026-12-09 | Phase 2 reviewed and approved, with fixups before the PR | Gameplan v1.3 |
| 2026-12-09 | CI runs `alembic upgrade head`, `alembic check` and a downgrade/upgrade round trip before pytest | Catches a model change without a migration |
| 2026-12-09 | `conftest.py` aborts unless the database name is exactly `samarthansathi_test` | A test must never touch the dev database |
| 2026-12-09 | Coverage traces greenlets (`[tool.coverage.run] concurrency`) | Without it, async route code is under-reported (dispatch route 52% vs 92%) |
| 2026-12-09 | Concurrency tests stay in the default test run | About 0.5 s; they test the project's main claim |
| 2026-12-09 | Unpushed branches may be tidied with fixup rebases; push only when the prompt says so | Section 5; CLAUDE.md reworded to match |
| 2026-12-09 | Dispatch to an unknown resource returns 404, not 409 | Phase 3.2 |
| 2026-12-09 | NLP `xfail`s point at Phase 4.4, so Phase 3 ends with only those left | Phase 3 and 4 exits |
| 2026-12-09 | `backend/README.md` deleted in the Phase 2 fixups | The root README and CLAUDE.md cover it |
| 2026-12-09 | CI uses a Postgres service container, not docker-compose | docker-compose gets verified in Phase 5.1 |
| 2026-12-09 | The queue's partial index and its `WHERE` change together | Phase 6.1 |
| 2026-12-09 | Phase 3A reviewed and approved, with fixups before merge | Gameplan v1.4 |
| 2026-12-09 | Phase 3 split into sessions 3A/3B/3C with their own PRs; the ruff cleanup ran first | Smaller reviews; touched files must pass lint |
| 2026-12-09 | Explain-back questions feed plain-language lessons in the review chat; interview practice before the resume bullets | Krish learns the code alongside the build |
| 2026-12-09 | One matching radius cap (60 km) for every urgency level, replacing the per-level caps | A smaller cap at U1 could return no match for the most critical requests; the distance weight already puts nearby resources first |
| 2026-12-09 | Raw message text is not logged | Messages can contain phone numbers (Phase 8.6) |
| 2026-12-09 | A traceback logged twice (500 handler and uvicorn) is accepted | Avoids `BaseHTTPMiddleware`; listed as a known gap |
| 2026-12-09 | The queue response keeps reading the JSON payloads until Phase 6 | Values are identical; Phase 6 rewrites the queue |
| 2026-12-09 | The per-commit check drops and recreates the test database before each commit | Older commits don't know newer migrations |
| 2026-12-09 | Phase 3B reviewed and approved, with fixups before merge; session 3C folded into 3B | Gameplan v1.5 |
| 2026-12-09 | O1 decided: strict TypeScript, API types generated from the OpenAPI schema, CI fails if they drift | ADR 0016 |
| 2026-12-09 | TypeScript pinned to 5 | `openapi-typescript` doesn't support TypeScript 7 yet |
| 2026-12-09 | Reporter corrections are applied on submit; the original extraction is kept in `reporter_corrections` | ADR 0017; labelled data for Phase 4 |
| 2026-12-09 | A corrected place that can't be resolved keeps the report, without coordinates and flagged | Never drop an SOS over a place-name typo |
| 2026-12-09 | Matches are refetched after a dispatch | Stock on the match cards must not go stale |
| 2026-12-09 | Frontend: Vitest + React Testing Library in CI; eslint and `tsc` in pre-commit; a local Playwright click-through with screenshots for every frontend phase | Tests prove each fix; the click-through proves the UI works |
| 2026-12-09 | `frontend/TESTING_GUIDE.md` deleted | Out of date; the README and the Playwright steps replace it |
| 2026-12-09 | Phase 4A reviewed and approved, with fixups before merge | Gameplan v1.6 |
| 2026-12-09 | Phase 4 split into 4A (measurement), Krish's labelling, and 4B (baseline, fixes, final score) | Labels need a human between the two sessions |
| 2026-12-09 | Test set: human-written, kept outside the repo, sha256 recorded here before scoring | A test the rule-writer has seen measures nothing |
| 2026-12-09 | Scoring rules fixed in ADR 0018 before any label existed | They can't be tuned to the numbers |
| 2026-12-09 | Several needs in one message: the primary need follows a fixed order (rescue › medical › water › food › shelter › blankets › transport › other) | Two labellers apply an order the same way |
| 2026-12-09 | Quantity is the number of units to send. When only a head-count is given and the need is per person (food, water, blankets), quantity equals the head-count | It's what matching and the suggested dispatch quantity use |
| 2026-12-09 | A missing person is labelled `rescue` | A search team is what gets sent |
| 2026-12-09 | Exactly between two urgency levels: label the more urgent one | A missed emergency costs more than an extra visit |
| 2026-12-09 | A message the validator refuses is scored as U5 | A refused emergency must count as a critical miss |
| 2026-12-09 | The demo correction (dev-081) is dropped; reporter corrections are imported only once real reporters exist (Phase 8) | Today's corrections are test-run data |
| 2026-12-09 | Eval result files stay gitignored; a metrics-only JSON is committed for the baseline and the final score | Results contain message text; the numbers must still be reproducible |
| 2026-12-09 | Dev set labelled by Krish: 80 Claude drafts plus 20 of his own messages, written with help from Gemini; urgency labelled by Krish on every row | Provenance recorded in `docs/nlp.md` |
| 2026-12-09 | Test set sealed: 50 messages written and labelled by Krish, sha256 `39794bbe…a582` | Section 6, Phase 4 |
| 2026-12-09 | Phase 4 gets a third session: 4C scores the test set once, on the baseline commit and on the final commit | The test set stays unopened until every fix is done |
| 2026-12-09 | Claude Code never edits Krish's labels; a label it disagrees with goes in the report as a question | The labels are the ground truth |
| 2026-12-09 | Phase 4 reviewed and approved (4B, 4C) | Gameplan v1.8 |
| 2026-12-09 | Non-requests are stored at U5 with a `not_a_request` flag, not refused; an undenied danger sign always makes a request; a need keyword does only with a request verb | Never drop an SOS; a wrong "not a request" is now cheap |
| 2026-12-09 | Extra metrics: emergency recall, U1 recall, over-triage (ADR 0020) | The U3 request floor makes the critical-miss rate near zero by construction |
| 2026-12-09 | Test results: on the 42 held-out messages, critical misses 21/30 → 2/30, emergency recall 5/30 → 18/30, U1 recall 2/20 → 6/20, need type 10/31 → 17/31 | Dev went much further (U1 recall 29/36): most of the dev gain was overfitting |
| 2026-12-09 | Headline numbers use the 42 held-out messages, not all 50 | test-001…008 are copies of dev messages |
| 2026-12-09 | The labelling guide stands: non-requests are U5, multi-need primaries follow the fixed order. The test labels that differ stay as scored and are listed as a limitation | The sealed labels can't change after scoring |
| 2026-12-09 | NLP rules frozen; ML/LLM tier deferred until after v1 (ADR 0021 accepted with that timing) | Ship v1 first (D10); a fair experiment needs a new held-out set |
| 2026-12-09 | Phase 5A reviewed and approved, with fixups before merge | Gameplan v1.9 |
| 2026-12-09 | Phase 5 split into 5A (deploy prep, no accounts), Krish's deploy from `docs/deploy.md`, and 5B (live checks, README) | Accounts are needed only after 5A |
| 2026-12-09 | Dashboard at `samarthansathi.krishcodes.dev` (Vercel), API at `api.samarthansathi.krishcodes.dev` (Render); DNS at Namecheap | onrender.com is a public suffix, so an API there would make Phase 7's cookie third-party, which Safari blocks (ADR 0022) |
| 2026-12-09 | Migrations run when the container starts, so the API runs as one instance | Render Free has no pre-deploy step (ADR 0022) |
| 2026-12-09 | `VITE_API_BASE_URL` includes `/api/v1` | The client joins paths onto it, the same as the local default |
| 2026-12-09 | Per-IP limits on the write routes, per minute: preview 30, submit 10, dispatch 30, both feedback routes 10 shared. The client IP is read from the right of `X-Forwarded-For` | ADR 0023; the proxy assumption is checked on the live service in 5B |
| 2026-12-09 | The nightly reset empties every table, resources included, and re-seeds in one transaction | The demo always returns to the same 33 resources |
| 2026-12-09 | Render deploys `main` only after CI passes (`autoDeployTrigger: checksPass`) | A red commit never goes live |
| 2026-12-09 | The demo banner shows in every environment | Simpler, and tested |
| 2026-12-09 | Nothing keeps the free services awake (no uptime pinger); cold starts are accepted | Neon's free compute covers about 400 hours a month at the smallest size, not a full month |
| 2026-12-09 | The Vercel project lives in the account tied to the krishcodes-dev GitHub; a project in any older account is deleted after the switch | One account owns the live link |
| 2026-12-09 | TLS to Neon doesn't verify the server certificate, and channel binding is dropped; listed as a known gap | Fixed with `verify-full` in Phase 7.4 |
| 2026-12-10 | Phase 5B reviewed and approved, with fixups before merge | Gameplan v1.10 |
| 2026-12-10 | The UI/UX polish ran inside 5B, before the GIF was recorded; no UI library added | The README shows the polished UI. One visual system in `index.css`; every page fits 390 px with 44 px tap targets |
| 2026-12-10 | `TRUSTED_PROXY_HOPS=3` on Render: `X-Forwarded-For` arrives as client-sent entries, the visitor, a Cloudflare edge, then Render's load balancer | Measured with a temporary echo route, 40 of 40 requests (ADR 0023). Fewer hops would make visitors share buckets; more would trust a forgeable entry, so re-run deploy.md §10 if Render changes its proxy chain |
| 2026-12-10 | The dashboard starts as "Connecting", shows a waking message and retries for about 2.5 minutes before "Backend unreachable"; the report form warns that a submit can take a minute after idle | A sleeping free server must not look broken to a first-time visitor |
| 2026-12-10 | `/report`: the existing report form on its own public page, with no API change | The landing page needed a way in; Phase 8.2 adds the reference code and status lookup |
| 2026-12-10 | Render's health check uses a route that doesn't touch the database; `/health` keeps its database check for people and the dashboard | Render checks every few seconds while the API is up, so a database check there keeps Neon awake for as long as the API is |
| 2026-12-10 | Timer-based polling in the dashboard pauses while its tab is hidden | A forgotten tab must not keep the API and Neon awake |
| 2026-12-10 | The Blueprint uses Render's default auto-sync: a `render.yaml` change on `main` applies by itself. "Manual sync" is a button that forces a sync | Corrects the 5B prompt, which read the button as the setting |
| 2026-12-10 | README GIF at 640 px (418 KB), under the repo's 500 KB large-file hook | The hook stays as it is |
| 2026-12-10 | Phase 5 exit: the 14 README links pass; the cold-start check is still open, because the API was never found asleep (four tries, up to 46 idle minutes) | Krish finds what keeps it awake (Render logs, Neon usage) and watches one real cold start |
| 2026-12-10 | After v1 the build pauses for interview preparation; Phase 6 starts when Krish resumes it | The job search comes first (D10) |
| 2026-12-10 | Repository made public after a full-history secret scan (gitleaks over every ref: only detect-secrets fingerprints, no real secrets) | Recruiters can read the code; public repos get free Actions minutes |
| 2026-12-10 | deploy.md §10 finished: a phone on mobile data kept its own allowance while the laptop's was used up | One bucket per visitor, confirmed from two networks |
| 2026-12-10 | Build resumed alongside Krish's DSA preparation; learning the codebase comes after DSA. Reviews skip the lessons, and each report's explain-back questions stay as the study list | Krish's call |
| 2026-12-10 | Phase 6 split into 6A (lifecycle, dispatch, locks, audit), 6B (providers, resources, quantity correction, resource audit) and 6C (screens) | Smaller reviews |
| 2026-12-10 | Phase 6A reviewed and approved, with fixups before merge | Gameplan v1.11 |
| 2026-12-10 | Request states: new, in_progress, fulfilled, closed, cancelled, duplicate. Migration 0004 maps dispatched → in_progress, resolved → closed, invalid → cancelled; its downgrade is lossy | PostgreSQL can't drop enum values, so 0004 swaps in a new type and rebuilds the partial queue index |
| 2026-12-10 | Every status change goes through `services/lifecycle.py`; a manual `fulfilled` is allowed only when the requested quantity is unknown | One table of allowed transitions, tested pair by pair (ADR 0025) |
| 2026-12-10 | `requested_quantity` and `fulfilled_quantity` are columns; fulfilled is updated under the request's lock and always equals the sum of its dispatch logs (tested) | The queue and matches show the remaining need without reading JSON |
| 2026-12-10 | The queue reads only real columns; the JSON payloads stay in the response for display (place name, contact, flags, reasoning) | Resolves the Phase 3 deferral |
| 2026-12-10 | A dispatch defaults to the remaining need (or 1 when it's unknown), may exceed it, and is refused unless the request is new or in_progress | The dispatcher may know more than the extraction |
| 2026-12-10 | Lock order: request rows first (`FOR NO KEY UPDATE`, in id order when there are two), then the resource (`FOR UPDATE`) | One order on every path rules out deadlocks; NO KEY UPDATE doesn't block foreign-key checks (ADR 0024) |
| 2026-12-10 | A duplicate must point at a request that isn't itself a duplicate, checked with both rows locked | Otherwise A → B and B → A can both succeed, and both messages drop out of the queue |
| 2026-12-10 | `audit_events`: written in the same transaction as each dispatch and status change, with a bigint identity id and never the message text | An event exists exactly when its change does; the id keeps events in order |
| 2026-12-10 | A dispatcher can correct an open request's requested quantity (audited); setting it at or below what has been sent fulfils the request. Built in 6B | The extracted quantity can be wrong, and one correction covers both too high and too low |
| 2026-12-10 | Requests already in_progress whose dispatches cover their need stay in_progress after 0004 | Demo data; the nightly reset clears it |
| 2026-12-10 | Status buttons, the request detail and the fulfilled card's Find Resources toggle wait for 6C; until then the status action is API-only | 6C redesigns those screens |
| 2026-12-10 | Phase 6B reviewed and approved with no fixups | Gameplan v1.12 |
| 2026-12-10 | Providers are a table (name unique ignoring case, no personal data); migration 0005 and the seed give the seeded providers the same uuid5 ids | The nightly reset and any later seed line up with the migrated rows |
| 2026-12-10 | Resource availability is derived (archived, out of stock, available), never stored; matching and dispatch filter it in SQL, served by `ix_resources_matchable` | One source of truth: the stock and `archived_at` |
| 2026-12-10 | Stock changes are signed deltas with a reason, under the resource lock; absolute values are refused | A restock can't overwrite a dispatch that commits at the same moment |
| 2026-12-10 | Resources are archived, never deleted; `dispatch_logs.resource_id` is ON DELETE RESTRICT. Archived resources can still be restocked | History can't vanish with a resource; a restock can come before a restore |
| 2026-12-10 | A dispatcher corrects an open request's quantity with `POST /requests/{id}/quantity`; at or below what was sent, the request becomes fulfilled automatically | Built as decided in the 6A review |
| 2026-12-10 | Coordinates of new and edited resources must lie in `MUMBAI_SERVICE_REGION`; quantities are capped at `MAX_UNITS` (1,000,000) | A resource outside the city never matches; a huge value would overflow a Postgres integer |
| 2026-12-10 | Provider names aren't Unicode-normalised | The seeded names are ASCII and API-created providers get random ids, so the two `lower()` functions never have to agree |
| 2026-12-10 | The resource and provider lists get a bounded `limit` (named default and maximum) and a stable order, not paging; built in 6C | Public creates are rate-limited but not capped, so an unbounded list could grow until the nightly reset |
| 2026-12-11 | Phase 6C reviewed and approved, with fixups before merge | Gameplan v1.13 |
| 2026-12-11 | Phase 6 exit met: a request goes from new to closed through partial dispatches, a quantity correction and a close, tested in the API and clicked through | Met once #15 is merged |
| 2026-12-11 | A request detail page at `/requests/:id`. The API returns each request's `allowed_actions`, computed by `services/lifecycle.py`, and the page shows only those | One source of truth for the state machine; in Phase 7 roles change what each user may do, which only the server knows |
| 2026-12-11 | Automatic status events record their cause (a dispatch or a quantity correction) | The timeline reads the cause instead of guessing it from the previous row |
| 2026-12-11 | The detail page and the dashboard refetch when their tab becomes visible again; nothing polls on a timer | Live updates arrive with SSE in Phase 7; a timer would keep the free API awake |
| 2026-12-11 | Lists default to 100 and allow at most 500; the admin screens ask for 500 and the duplicate picker for the first 200 open requests | Demo-sized; search can come when the data outgrows it |
| 2026-12-11 | The admin screens are open to everyone until Phase 7's login, with a note saying so | Public demo; the nightly reset undoes edits |
| 2026-12-11 | A resource's own dispatch history waits for the audit view (7.5); the README GIF stays until README v2 (9.2) | No per-resource route yet; the GIF is still accurate |
| 2026-12-11 | Phase 6C fixups reviewed and approved; #15 merged (main `a6f9884`). Phase 6 is complete | Gameplan v1.14 |
| 2026-12-11 | `allowed_actions` also comes back from submit, the status change and the quantity correction | The page never needs a second request to know its buttons |
| 2026-12-11 | Phase 7 split into 7A (accounts, roles, login, sign-in screens), 7B (live queue, hardening) and 7C (role-based screens, audit view) | Login and the frontend's sign-in ship together, so the live site never breaks between sessions |
| 2026-12-11 | Phase 5 closed: a real cold start took about 36 s to a usable dashboard, with the waking message and no error | The last Phase 5 exit check |
| 2026-12-11 | Phase 7A reviewed and approved, with fixups before merge | Gameplan v1.15 |
| 2026-12-11 | Route policies: public (health, preview, submit, reporter feedback, sign-in), dispatcher (the queue, a request and its actions, dispatcher feedback, reading resources and providers), admin (every resource and provider write, stock included). A test fails if a route has no policy | ADR 0027 |
| 2026-12-11 | Access token: an HS256 JWT valid 15 minutes, kept in memory. Refresh token: random, stored hashed, valid 7 days, rotated on every use, in an HttpOnly, Secure, SameSite=Lax cookie on the auth path | Nothing a page script can read outlives a reload; the cookie works because both sites are on krishcodes.dev |
| 2026-12-11 | A rotated refresh token presented again within a short grace window gets a new pair in the same family; after the window, it revokes the family. One tab never runs two refreshes at once | Two tabs, or two calls in one tab, refreshing together don't sign the user out; a stolen token still ends the session |
| 2026-12-11 | argon2id at 19 MiB, 2 passes and 1 lane, at most 2 hashes at once; CI measures the peak with more logins than that in flight | The worst case has to fit Render's 512 MB |
| 2026-12-11 | Login limits: per IP; per email, failed attempts only, and the published demo accounts are exempt | A script can't lock recruiters out of the shared demo accounts, whose passwords are public anyway |
| 2026-12-11 | The production image refuses to start without a JWT_SECRET of at least 32 bytes, and its error never echoes settings | A missing secret keeps the old version serving instead of signing tokens with a weak key |
| 2026-12-11 | Phase 7A fixups reviewed and approved; #16 merged (main `88644cb`). The live site signs in, and a dispatcher at /admin gets "Not allowed" | Gameplan v1.16 |
| 2026-12-11 | argon2 runs on its own pool of 2 threads. CI fires three waves of 6 logins and fails on more than 5 MiB of growth or a peak of 420 MiB (measured 387, 387, 386; peak 390) | On the shared threadpool every thread that had hashed kept a 19 MiB block (425 → 444 MiB across the waves), which would grow for days on a live server |
| 2026-12-11 | The nightly reset runs on two off-peak schedules, 02:47 and 04:13 IST | GitHub runs schedules best-effort: one run started 12 h late and one never started; the reset is idempotent |
| 2026-12-11 | After a deploy that adds seeded rows (demo accounts, providers), run the reset by hand before using them | The container runs migrations at start, not the seed |
| 2026-12-11 | Phase 7B reviewed and approved, with fixups before merge | Gameplan v1.17 |
| 2026-12-11 | O2 decided: in-process pub/sub. Events are published after the commit and carry only a kind and an id; clients refetch. LISTEN/NOTIFY if there is ever more than one instance (ADR 0028) | One instance runs; no message text or contact details travel over the stream |
| 2026-12-11 | The dashboard reads the stream with fetch, the token in the Authorization header and never in the URL. The stream closes while the tab is hidden and ends when the token expires | Access logs record URLs; a forgotten tab mustn't keep the free server awake |
| 2026-12-11 | A cap on open streams, sized by measuring the docker job's peak with every stream open | Each stream holds memory on a 512 MB server |
| 2026-12-11 | Verified TLS to Neon for both drivers, against the CA bundle file rather than `sslrootcert=system` (the psycopg2 wheel's OpenSSL looks for CAs in a build path that doesn't exist). Channel binding on the migration connection only, since asyncpg has none (ADR 0029) | Closes the known gap from 5A; a failed check stops the migration step, so the old version keeps serving |
| 2026-12-11 | Security headers on every API response, a strict CSP on the dashboard (no inline script or style), and HSTS without includeSubDomains or preload | .dev is preloaded as a whole TLD, so every krishcodes.dev host is already HTTPS-only; the rest of the domain isn't this project's |
| 2026-12-11 | CORS uses Starlette's stock middleware: the dashboard's origin only, with credentials, GET/POST/PATCH, and the Authorization and Content-Type headers | Browsers act on Access-Control-Allow-Origin, which other origins never get; a subclass added code without adding protection |
| 2026-12-11 | Every public route has a rate limit except `/health/live` and `/`, enforced by a test that walks them; `/health` allows 30 a minute per IP | `/health` queries the database |
| 2026-12-11 | The dashboard shows whether live updates are connected; built in 7C | People should know when updates pause |
| 2026-12-11 | Phase 7B fixups reviewed and approved; #18 merged (main `ff6b02a`) | 100 open streams measured at 3–5 MiB, so `MAX_STREAMS` stays 100. On the live site events arrive one at a time, 1–17 ms after a write, with no proxy buffering |
| 2026-12-11 | Phase 7C reviewed and approved, with fixups before merge | Gameplan v1.18 |
| 2026-12-11 | Phase 7 exit met: a test sends every non-public route without a token and gets 401, and two signed-in browsers saw a new request live through Render and Cloudflare | Met once #19 is merged |
| 2026-12-11 | A page refetches every time its stream opens, the first open included | Events aren't replayed. Without it, anything that happened during the reconnect at token expiry (every 15 minutes, 1–3 s) never showed; missed in the 7B review |
| 2026-12-11 | Screens follow the role. Both roles: the dashboard and resources, including a resource's page with its dispatches and timeline. Admins also: providers and the audit log. Write controls aren't rendered for a dispatcher; old `/admin` links redirect | The server stays the authority (ADR 0027); the screens stop offering what it would refuse |
| 2026-12-11 | The audit log (`GET /audit`, admins) pages back by id (`before_id`) and names each subject with joins in the same query: a request by its need and extracted place, a resource by provider and place. Never a message's text or contact details. Every audit event the API returns has `actor_email` | Keyset paging has no gaps or repeats while events are added; the place makes a request recognisable |
| 2026-12-11 | The live status says "Reconnecting" only after 10 s without a stream | Longer than the routine reconnect at token expiry, so that one never flashes |
| 2026-12-11 | One stream per page stays | An app-wide stream would only remove a blank status of a few hundred ms between pages |
| 2026-12-11 | uvicorn ends open streams 5 s after SIGTERM (`--timeout-graceful-shutdown`) | In a deploy, Render keeps the old instance for 60 s after moving traffic to the new one, then allows up to 30 s after SIGTERM. Streams on the old instance miss the new one's events until they reconnect and refetch; the flag cuts the 30 s to 5 |
| 2026-12-11 | Phase 7C fixups reviewed and approved; #19 merged (main `44cbd71`). Phase 7 is complete | Gameplan v1.19 |
| 2026-12-11 | On the one deploy measured, the old instance's stream ended within about 5 s of the new version taking traffic, not 60 s later | One sample; ADR 0028 keeps about 65 s as the bound |
| 2026-12-11 | uvicorn logs one ERROR traceback for each stream it cancels at a deploy | Accepted noise, explained in ADR 0028 |
| 2026-12-11 | Phase 8 split into 8A (intake, reference codes, SOS page, status lookup, masking), 8B (outbound messages, Telegram) and 8C (WhatsApp, the recording) | Accounts are needed only from 8B; each channel gets its own review |
| 2026-12-11 | Every request gets a reference code: 8 random Crockford base32 characters, shown as XXXX-XXXX, unique | Easy to read out (no I, L, O or U); about 10^12 values, so a rate-limited public lookup can't find codes by guessing |
| 2026-12-11 | The public status lookup shows only the status in plain words and when it changed. A duplicate shows its original's status, without the original's code | No personal data; another reporter's code is theirs |
| 2026-12-11 | Intake is idempotent on (channel, external id). The web form sends its own message id, tied to its text, so a retry after a slow wake-up doesn't create a second request | One request per message, also for concurrent deliveries |
| 2026-12-11 | The API masks phone numbers in every response that returns a stored request: the contact and any number inside the message, all but the last 2 digits. Preview isn't masked (it stores nothing and echoes the caller's own text). No reveal in the demo | The demo's passwords are public, so masking only on screen would hand real reporters' numbers to anyone. Reporters are reached through their own channel or their code |
| 2026-12-11 | Phase 8A reviewed and approved, with fixups before merge | Gameplan v1.20 |
| 2026-12-11 | Rate-limit tests pin the limiter's own clock, never `time.monotonic` itself | With the real clock a test's burst could straddle a fixed window's edge and fail by chance; patching `time.monotonic` also freezes asyncio's timers |
| 2026-12-11 | Masking also covers the free text staff type: status reasons, dispatch notes, and the reason and notes inside audit events. Names of resources and providers stay as typed | A dispatcher may copy a reporter's number into a note |
| 2026-12-11 | Reference codes may appear in access logs (the status and find-by-code paths) | A code reveals only a status; written in docs/privacy.md |
| 2026-12-11 | A redelivery is matched on its text alone | The form gives changed corrections a new id, and the bots send no corrections |
| 2026-12-11 | A new reference code is checked against existing ones by a read; two requests drawing the same new code at the same instant would give one 500, whose retry succeeds | About 1 in 10^12 per pair (ADR 0030) |
| 2026-12-11 | The per-commit check keeps the names of failing tests | One failure in 8A couldn't be identified |
| 2026-12-12 | Phase 8A fixups reviewed and approved; #20 merged (main `6378cd1`) | Live: the rows from before the merge got codes, a redelivery made no new request, and no response carried an unmasked digit |
| 2026-12-12 | The Telegram bot is @samarthansathi_bot, created by Krish with BotFather. Its token and webhook secret live only in Render's environment | A token in a chat, a file or a URL could leak. The Bot API puts the token in every request URL, so no log line may carry one |
| 2026-12-12 | Render stays on the free plan for now; Starter perhaps next month. The first Telegram message after 15 idle minutes waits about a minute for its reply | Krish's call. Telegram retries, and intake is idempotent, so nothing is lost or doubled |
| 2026-12-12 | The site and the bot say plainly that this is a demo, not an emergency service, and to call 112 in an emergency | A public bot could reach someone in real trouble |
| 2026-12-12 | Every outbound message is an outbox row with a unique key, written in the transaction of the change that causes it and sent after the commit. Leftovers are sent at startup; nothing polls the table | A message exists exactly when its change does, goes out once, and survives a restart. A poll would keep Neon awake (section 4) |
| 2026-12-12 | A reporter on a chat channel is messaged when the report is received, goes in progress, is fulfilled, is cancelled or is merged as a duplicate. Never a reason or a note | One message per real change; staff text is internal |
| 2026-12-12 | The bot answers in private chats only and keeps the chat id, nothing else about the sender | In a group, other members would see the reports; the chat id is all a reply needs |
| 2026-12-12 | The Telegram webhook is limited per sender, not per IP | Every update comes from Telegram's servers, so a per-IP limit would throttle every reporter together |
| 2026-12-12 | The app registers the Telegram webhook itself at startup, keeping pending updates; a failure is logged and never blocks the boot | The token lives in one place, and Krish has no command to run |
| 2026-12-12 | The status sentences move to the API, used by the status page and the bot alike | One wording for reporters on every channel |
| 2026-12-12 | Phase 8B reviewed and approved, with fixups before merge | Gameplan v1.22 |
| 2026-12-12 | Status messages are created from the `status_changed` audit row as it is flushed, in the same transaction | Every path that changes a status writes that row, so none can skip its message |
| 2026-12-12 | Outbox rows carry `next_attempt_at`: both the time of the next retry and the lease of a send's claim | A claim held by an instance that dies lapses on its own |
| 2026-12-12 | Web reporters hear about changes only through the status page | The demo has no email, SMS (D7) or push channel |
| 2026-12-12 | An edited Telegram message isn't read. The bot answers it once, asking for the change as a new message | An edit can carry a correction that silence would lose; deciding which text wins isn't worth it in a demo |
| 2026-12-12 | One 8B commit (`fcd711a`) doesn't match its generated API types; the next one does | The branch was pushed, so its history stays |
| 2026-12-12 | The one `test_live` failure is fixed at its cause, not retried | The per-commit check now keeps failing test names |
| 2026-12-12 | Telegram goes live after the merge: Krish adds the token and the webhook secret in one save, then checks it with his phone | The Phase 8 exit needs a real delivery |
| 2026-12-12 | Phase 8B fixups reviewed and approved; #21 merged (main `ff928e4`) | The `test_live` failure was reproduced and fixed at its cause, with four other tests that leaned on the runner's speed |
| 2026-12-12 | Telegram is live. On Krish's phone the replies were instant, and a dispatch from the dashboard reached the bot | The Telegram half of the Phase 8 exit. The server was awake; a cold one adds about a minute |
| 2026-12-12 | WhatsApp updates are handled inline, like Telegram's: the webhook answers 200 only once the message is stored | An immediate 200 with the work in the background (8.4's first plan) could acknowledge a message that a crash then loses. Meta retries anything but a 200 for up to 7 days, and intake is idempotent. If speed ever matters, store the raw update first (an inbox) and process it after |
| 2026-12-12 | WhatsApp gets its own Meta app and business portfolio, with a system user's token. The token, the app secret and the verify token live only in Render's environment | Nothing is shared with another project; the dashboard's temporary token expires within a day |
| 2026-12-12 | A WhatsApp reply outside the 24-hour window, or to a number not on the test number's list, fails at once with a plain reason | Neither fixes itself on a retry. The nightly reset keeps every demo request younger than 24 hours |
| 2026-12-12 | No public WhatsApp link; the demo recording (8.7) shows it instead | The test number reaches only the 5 phones on its list |
| 2026-12-12 | Phase 8C reviewed and approved with no fixups | Gameplan v1.24 |
| 2026-12-12 | WhatsApp replies address the user's business-scoped user id (BSUID) through `recipient`, and the phone number only when a message has no BSUID | Meta's guidance, and the stored id isn't a phone number. If the test number refuses a BSUID, switch to the phone number in a small follow-up. No automatic fallback: it would mean storing both |
| 2026-12-12 | The Graph API version is pinned at v27.0 | The current version in Meta's docs on 2026-12-12 |
| 2026-12-12 | Meta's error text is never stored; a code we don't know reads "WhatsApp refused it (code N)" | Meta's text could echo a credential, and the reason shows on the request page |
| 2026-12-12 | The access log blanks `hub.verify_token` | Meta sends the verify token in the verification request's URL |
| 2026-12-12 | `status` answers with the status only | The demo has no dispatcher contact; the 112 notice covers emergencies |
| 2026-12-12 | The matchable-index plan test no longer depends on a cost tie | On a fresh database the planner had no statistics and could pick either index |
| 2026-12-12 | #22 merged (main `7e414de`). WhatsApp receives live: reports from Krish's phone reached the queue with the WhatsApp badge | The first half of WhatsApp's part of the Phase 8 exit |
| 2026-12-12 | The first token in Render had expired. Krish revoked the old tokens and put in a new one | A token from the API Setup page lasts a day at most; a system user's token set to never expire doesn't |
| 2026-12-12 | WhatsApp replies go to the phone number whenever a message has one, and to the BSUID only when it doesn't; the stored sender is that phone number. This replaces the BSUID-first row above | The test number refused every reply addressed to a BSUID (131030, not on its list): its list holds phone numbers. The phone number is kept like the BSUID was: never returned, never logged, deleted every night |
| 2026-12-12 | #23 merged (main `7eb0efa`). Phase 8's exit is met: on each of Telegram and WhatsApp a report from Krish's phone made one request, got its code, answered `status`, and received "Help is on the way" after a dispatch | WhatsApp at 10:19 IST, Telegram the night before |
| 2026-12-12 | The demo video (8.7) waits for the redesign | The video should show the finished look |
| 2026-12-12 | Phase 9 grows: a security audit and a UI redesign come before the final docs, as sessions 9A–9E | Krish wants it to look, and hold up, like a finished product before recording |
| 2026-12-12 | Dark theme only, for now | Half the work and contrast checks of two themes |
| 2026-12-12 | The visual direction is the dark operator console of Masum Billah's "AI-powered Emergency Response" Dribbble concept: near-black and navy, a calm blue accent, a list beside a map, an atmospheric front page. The brand, imagery and type are our own, and nothing comes from the company shown in the concept | A close feel without copying someone's design or a real company's brand |
| 2026-12-12 | A map of requests and resources from their stored coordinates. A dispatch never depends on it; the tile provider is chosen in 9C, with its terms checked | The data is real, so nothing on the map is invented |
| 2026-12-12 | The frontend audit and design kit written on 2026-12-12 are the redesign's spec, with corrections: dark only, self-hosted fonts, the map, the held feedback form as a rule rather than a bug, and our own headline | Specific to this repo and checked against its code |
| 2026-12-12 | unslop (a Claude Code plugin) is used only as a polish pass after a screen is rebuilt, never for generated images. The ui-ux-pro-max and Phoenix security skills aren't used | unslop targets AI-looking UI; the other two duplicate the design kit and Claude Code's own `/security-review` |
| 2026-12-12 | Better NLP comes later, with a new held-out set; the rules stay frozen until then | ADR 0021 |
| 2026-12-16 | 9A–9D merged (#24–#27): the security audit, the dark redesign, the workspace with its map, and the polish pass | Reviewed in chat, with fixups, before each merge |
| 2026-12-16 | WhatsApp is off in the live demo: Meta restricted the test account until a business is verified | It worked end to end on 2026-12-12. The code stays; the site offers the web form and Telegram |
| 2026-12-17 | Bugs found while recording the video are fixed (#28–#31): place matching, message order, a send that crashed, the map after a deploy, PIN codes masked as phone numbers | Place matching changed under ADR 0021's bug-fix rule; the dev scores are the same and the test set wasn't scored again |
| 2026-12-17 | The demo video is recorded (8.7) and README v2 is written (#32) | It shows Telegram and the web form, not WhatsApp |
| 2026-12-17 | No load test (9.3) | Optional; the concurrency test already covers what the README claims |
| 2026-12-17 | Only the interview drill (9.4) is left. Better NLP waits for about 100 new messages from other people | ADR 0021 |

---

### Sources for section 4 (checked 2026-12-08)

- Render free tier: https://render.com/docs/free · pricing: https://render.com/pricing
- Render custom domains (Hobby includes 2; checked 2026-12-09): https://render.com/docs/custom-domains
- Render health checks (every few seconds while a service runs; checked 2026-12-10): https://render.com/docs/health-checks
- Neon free plan: https://neon.com/faqs/free-plan-limits-and-quotas
- WhatsApp pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- WhatsApp test number: https://developers.facebook.com/docs/whatsapp/cloud-api/get-started/
- Twilio SMS to India (one-way only): https://support.twilio.com/hc/it/articles/223134167
- DLT registration and no inbound SMS in India: https://plivo.com/docs/messaging/concepts/dlt-registration-process
