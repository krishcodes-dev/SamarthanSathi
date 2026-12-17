# CLAUDE.md

Guidance for Claude Code in this repo. The plan lives in `docs/gameplan.md` (read-only).

## What this is

SamarthanSathi is a crisis-request triage system for Mumbai. A FastAPI backend turns a free-text
SOS message into a structured request (need type, quantity, location, contact), scores urgency
U1–U5 with rules, ranks resources of the same type by urgency-weighted distance and quantity, and
dispatches with a `SELECT … FOR UPDATE` row lock. A React dashboard drives it.

**Current state (honest):** a February 2026 hackathon prototype, mid-rebuild.

- It runs on **PostgreSQL only** (SQLite support was dropped in Phase 1).
- The NLP is keyword rules, regex and spaCy NER, fixed against a labelled dev set (docs/nlp.md,
  ADR 0019). Nothing is trained. It was scored once on the test set in Phase 4.5 and is now frozen
  (see "The NLP test set").
- The schema comes from Alembic migrations. Auth (Phase 7A, ADR 0027): two roles, a JWT and a
  rotated refresh cookie, one policy per route. pytest runs in CI (GitHub Actions);
  known bugs are strict `xfail`s.
- Known bugs are listed in `docs/architecture.md` ("Known gaps") and `docs/api.md` ("Known issues").

## Layout

```
backend/
  app/main.py              FastAPI app, lifespan (spaCy and DB checks), CORS, routers
  app/api/routes/          audit.py, auth.py, requests.py, preview.py, feedback.py, providers.py, resources.py, stream.py (SSE),
                           status.py (the public status lookup), telegram.py (the bot's webhook), whatsapp.py (Meta's
                           verification and webhook); /health is in app/api/health.py
  app/api/policies.py      the three route policies (public, require_dispatcher, require_admin)
  app/core/                config.py (get_settings, reads backend/.env; database URLs and verified TLS), database.py (get_engine,
                           get_db), rate_limit.py, security_headers.py, body_limit.py
  app/models/              SQLAlchemy models: crisis.py (requests, inbound messages, providers, resources, dispatch logs), feedback.py, audit.py, user.py
  app/schemas/crisis.py    Pydantic request/response models; every request body inherits base.py's InputModel
  app/services/            pure logic: pipeline (validate → extract → score), extraction,
                           hybrid_extraction, intent, location, geocoding, urgency, matching, validator,
                           lifecycle, auth (argon2 hashing, JWTs, refresh-token hashes), live (the SSE broker;
                           events published after commit), audit (events with actor emails and labels, one query),
                           intake (every channel's entry point, idempotent on the message), reference_codes,
                           masking (phone numbers, applied only in the response schemas), outbox (messages to reporters,
                           sent after the commit), reporter_messages (every text a reporter reads), report_status,
                           telegram (the Bot API transport and the update handler), whatsapp (the Graph API
                           transport, the signature and the update handler), conversation (what both chat
                           channels share)
  app/utils/               geo.py (haversine), logger.py
  alembic/versions/        migrations (0001_baseline … 0009); every schema change is a new migration
  scripts/export_openapi.py  prints the OpenAPI schema (imports the app, no database) for gen:api
  scripts/                 also smoke.sh, login_waves.sh + stream_load.sh (memory gates), stop_with_stream.sh (stop in the grace), check_db_tls.py + tls_postgres.sh (TLS proof in CI)
  seed_resources.py        idempotent upsert of 33 demo Mumbai resources, their providers and the 2 demo accounts
  reset_demo.py            nightly demo reset (needs DEMO_RESET_CONFIRM=yes), then 6 sample reports via intake; run by demo-reset.yml
  Dockerfile               the production image (Render); scripts/smoke.sh tests a running API
  eval/                    NLP eval: dataset.py (CSV format + checker), metrics.py, run.py (make eval);
                           data/ holds dev.csv and test.csv (spent, never modify); metrics/ holds
                           the committed metrics-only JSONs; results/ is gitignored
  tests/                   pytest: conftest.py (test DB, rollback per test, network blocked), factories,
                           unit, API and concurrency tests
frontend/
  src/api/client.ts        axios client (VITE_API_BASE_URL, default http://localhost:8000/api/v1)
  src/api/schema.ts        generated from the OpenAPI schema (npm run gen:api); never edit by hand
  src/store/useStore.ts    Zustand store; useSession.ts holds the sign-in (access token in memory only)
  src/pages/, src/components/, src/utils/   TypeScript (strict); tests sit next to the code (*.test.tsx)
                           pages: landing, report, status (public, by reference code), login, dashboard,
                           request and resource pages,
                           resources list (both roles), admin/ (providers, audit log: admins only)
                           components: AppShell (signed-in screens: rail, top bar or bottom nav by width),
                           PublicLayout, Dialog (the one modal, native <dialog>) + FormParts (field errors, its action bar), Logo, BrandLoader + WakingNotice
                           workspace: QueueList (rows, roving focus), RequestPanel (one request, in the pane
                           and on its page), DispatchButton, QueueMap + MatchesMap on LeafletMap (lazy chunk;
                           pins built as text, never HTML: ADR 0038)
  src/index.css            the design tokens (CSS variables, dark only) and the shared classes (.btn-*, .card,
                           .chip, .field, .notice-*); tailwind.config.js maps the tokens, no raw palette (ADR 0037)
  src/assets/brand/        the marks the app uses; public/ holds the favicons, manifest and og-image
  scripts/check-no-data-urls.mjs  run by npm run build: fails if built CSS or JS holds a data: URL
                           (vite.config.js points Leaflet's empty tile image at public/leaflet-empty.gif)
  src/utils/useLiveEvents.ts  the live stream (refetch on every open; useLiveState for LiveStatus)
  src/utils/               also map.ts (tiles, attribution, service region copy, the lazy LeafletMap),
                           useMinWidth.ts (layout by width), useLiveHealth.ts, reasons.ts (stripEmoji)
  src/test/                Vitest setup, fakeApi (HTTP faked at the axios adapter), test data
render.yaml                Render Blueprint for the API; frontend/vercel.json is the SPA rewrite
docs/                      deploy (runbook), gameplan, architecture, api, privacy, security, nlp, nlp-labelling, ADRs (docs/decisions/),
                           design/ (the redesign spec and README.md: tokens and corrections), brand/ (BRAND.md, SVG masters)
SECURITY.md                scope and private reporting; .gitleaks.toml is CI's secret scan config
.reports/                  local-only audit and phase reports (gitignored)
```

## Run it today

```bash
make setup-backend      # backend/.venv + requirements (the spaCy model is a pinned wheel URL in requirements.txt)
make setup-frontend     # npm ci (also needed before committing frontend files: the prettier hook uses it)
cp backend/.env.example backend/.env   # set DATABASE_URL; the file is gitignored
make db-reset           # drop/create samarthansathi_dev + _test, alembic upgrade head, seed
make dev-backend        # uvicorn on :8000
make dev-frontend       # Vite on :5173, open /dashboard
make db-migrate / db-seed / db-create / db-drop
make test               # pytest with coverage, on samarthansathi_test
cd frontend && npm test # Vitest (also npm run typecheck, npm run lint)
make gen-api            # regenerate frontend/src/api/schema.ts after any API change (CI checks it)
make eval-check FILE=…  # check a labelled CSV (docs/nlp-labelling.md)
make eval SPLIT=dev FILE=…  # score the NLP on a labelled CSV, offline (docs/nlp.md); METRICS_OUT=path
                        # writes a committable metrics-only JSON; SPLIT=test needs EXPECTED_SHA256
make format             # ruff format + prettier
make lint               # ruff check, eslint and tsc: gates, also in pre-commit and CI
docker build -t samarthansathi-api backend   # the production image (CI's docker job runs it)
```

Local PostgreSQL is Homebrew; `docker-compose.yml` is the alternative. Settings come from
`get_settings()` (cached); nothing reads the environment at import except `app/main.py`.
Never touch databases other than `samarthansathi_dev` and `samarthansathi_test`.
Geocoding calls OSM Nominatim over the network when a location isn't in the local landmark table.

Schema changes: edit the models, run `alembic revision --autogenerate`, then read and fix the
generated file (enum types, indexes, constraints, a working `downgrade()`), and check that
`alembic check` is clean and `downgrade base` / `upgrade head` both work.

## Coding conventions

Python (backend):
- Type hints on all new or changed functions.
- Thin routes: parse input, call services, map to a response. Logic lives in pure service functions
  that take plain values and are easy to unit test.
- Use the logger (`app/utils/logger.py` or `logging.getLogger(__name__)`), never `print`.
- No magic numbers. Every constant gets a name and a one-line comment saying why it has that value.
- Formatting: `ruff format` (line length 100). Lint config is in `backend/pyproject.toml`.

Frontend:
- TypeScript, `strict`. No `any` except at a commented boundary. API types come from the generated
  `src/api/schema.ts` (via the aliases in `client.ts`), never hand-written.
- Match the existing patterns: function components, Zustand for shared state, all HTTP calls go
  through `src/api/client.ts`, Tailwind for styling, lucide-react for icons.
- Formatting: prettier (`frontend/.prettierrc`).

## Testing

From Phase 2 on, new logic ships with tests (pytest for the backend, Vitest for the frontend). Don't change an expected
value to hide a bug; mark known-wrong behaviour `xfail` with a reason instead.

## The NLP test set

The test set is committed at `backend/eval/data/test.csv` and is spent: it was scored once in
Phase 4.5 (docs/nlp.md) and can't measure any later change. Never modify it, and never use it to
tune or check a rule.

The NLP rules are frozen. Any change to extraction, urgency, need type, location or quantity needs
a new held-out set first (ADR 0021), written and sealed the way the Phase 4 test set was.
Exception (ADR 0021 note): a bug fix, where the code did something other than intended, needs no new set if it wasn't tuned on labelled data, no dev metric drops, and it's recorded in docs/nlp.md under "Bug fixes after the freeze".

## Workflow rules (gameplan §5)

- One phase per session (or one step of a large phase). Stop at the end of it.
- At the end of the session write `.reports/phase-N.md`: what changed, commits, verification
  output, deviations, questions.
- Never edit `docs/gameplan.md`. If it conflicts with the code, note it under "Gameplan conflicts"
  in the phase report.
- Any design decision gets an ADR in `docs/decisions/` (copy `0000-template.md`).
- Update `docs/api.md` and `docs/architecture.md` when the contract or structure changes.
- Touched files must pass format (and, from Phase 3, lint). Run `pre-commit run --all-files`.

## Git rules

- Git: create branch `phase-N/<slug>` from `main`. Small commits, Conventional Commits format.
- Use the git identity that's already configured and never change it. Print `git config user.name` and `git config user.email` in your report.
- Never add Co-Authored-By lines, "Generated with Claude Code" or any AI attribution to commits, PR text or files. This repo goes on my job applications.
- Don't push, open PRs or merge unless the session prompt explicitly says to. Before a branch is
  first pushed, it may be tidied with fixup rebases so every commit passes its tests; once pushed,
  never rewrite its history (gameplan §5, "Pushing").
- Never commit .env files, anything in .reports/, databases, logs or model files.
