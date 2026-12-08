# Architecture

This describes the system **as it is today** (after Phase 1: PostgreSQL, migrations), followed
by known gaps and the target architecture from `docs/gameplan.md` §8. Later phases update it.

## Current system

### Components

| Component | Where | What it does |
|---|---|---|
| Dispatcher dashboard | `frontend/src` (React 18, Vite, Zustand, Tailwind, axios) | Landing page (`/`) and dashboard (`/dashboard`): request queue, "Simulate Request" intake form, match list, dispatch, feedback |
| API | `backend/app/main.py`, `backend/app/api/` (FastAPI) | REST endpoints under `/api/v1`, plus `/` and `/health` |
| Validator | `services/validator.py` | Spam keywords, length 10–500, crisis-keyword check |
| Extraction | `services/hybrid_extraction.py` → `extraction.py`, `semantic.py` | Need type (keyword counts, spaCy-vector fallback), quantity (regex), location (spaCy NER, regex fallback), phone (`phonenumbers`) |
| Geocoding | `services/geocoding.py`, `services/location.py` | Fuzzy match against 50 hard-coded Mumbai landmarks; OSM Nominatim fallback (synchronous, 3 s timeout, in-memory cache) |
| Urgency scorer | `services/urgency.py` | Keyword and need-type points, people multiplier, bonuses → score 0–100 → U1–U5 |
| Matching | `services/matching.py`, `utils/geo.py` | Haversine distance + quantity fit, weighted by urgency level; top N |
| Dispatch | `api/routes/requests.py` | Row-locked stock decrement + dispatch log |
| Database | `core/database.py`, `models/`, `alembic/versions/` | PostgreSQL only, via async SQLAlchemy 2.0 and asyncpg. Engine and sessions are created lazily (`get_engine`, `get_sessionmaker`). The schema comes from Alembic migrations, never from the app |
| Settings | `core/config.py → get_settings` | pydantic-settings, built once on first use from the environment and `backend/.env` |
| Seed | `seed_resources.py → seed_resources` | Upserts 33 demo resources with deterministic ids (`seed_id`, uuid5 of the provider name) |
| Audit log | `utils/logger.py` | JSON line per submitted request, to stdout and `samarthansathi.log` in the working directory |

All of the NLP is rules plus pretrained spaCy (`en_core_web_md`) components. Nothing is trained on
project data.

### Request flow

```mermaid
flowchart LR
  UI["Dashboard<br/>Simulate Request form"] -->|POST /requests/preview| PV["preview route"]
  UI -->|POST /requests/submit| SB["submit route"]
  PV & SB --> VAL["validator"]
  VAL --> EXT["hybrid extraction<br/>keywords, regex, spaCy NER"]
  EXT -->|"keyword confidence < 0.7"| SEM["spaCy vector similarity"]
  EXT --> GEO["geocoding<br/>landmarks, then Nominatim"]
  GEO -.->|"HTTPS, sync"| NOM[("OSM Nominatim")]
  EXT --> RES["route re-resolves location<br/>against landmarks"]
  RES --> URG["urgency scorer"]
  SB --> DB[("crisis_requests<br/>indexed columns + JSONB explanations")]
  UI -->|GET /requests/queue| Q["queue route<br/>ORDER BY urgency_score DESC, created_at"] --> DB
  UI -->|GET /requests/id/matches| MT["matching"] --> RDB[("resources")]
  UI -->|POST /requests/id/dispatch/rid| DSP["dispatch<br/>SELECT ... FOR UPDATE"] --> RDB
  DSP --> LOGS[("dispatch_logs")]
  UI -->|POST /feedback/user| FB[("feedback_user")]
```

```mermaid
sequenceDiagram
  actor D as Dispatcher
  participant UI as React dashboard
  participant API as FastAPI
  participant NLP as extraction / geocoding / urgency
  participant DB as Database
  D->>UI: type SOS text (Simulate Request)
  UI->>API: POST /api/v1/requests/preview
  API->>NLP: validate, extract, geocode, re-resolve, score
  API-->>UI: extraction + urgency (not stored)
  D->>UI: Correct / Incorrect
  UI->>API: POST /api/v1/requests/submit (pipeline runs again)
  API->>DB: INSERT crisis_requests
  UI->>API: POST /api/v1/feedback/user
  UI->>API: GET /api/v1/requests/queue
  D->>UI: Find Resources
  UI->>API: GET /api/v1/requests/{id}/matches
  API->>DB: SELECT resources WHERE resource_type = need
  API-->>UI: top 3 with reasoning
  D->>UI: Dispatch N
  UI->>API: POST /api/v1/requests/{id}/dispatch/{resource_id}?quantity=N
  API->>DB: SELECT resource FOR UPDATE WHERE quantity >= N
  API->>DB: quantity -= N, INSERT dispatch_logs, status NEW to IN_PROGRESS, COMMIT
  API-->>UI: 201, or 409 if stock is insufficient
```

The dispatch lock prevents double-dispatch: 20 concurrent single-unit dispatches against stock 5
produce exactly 5 successes and 15 conflicts (409), re-checked after the Phase 1 migration.

### Data model

Created by `backend/alembic/versions/0001_baseline.py`. Ids and foreign keys are native PostgreSQL
`UUID`; analysis payloads are `JSONB`; every timestamp is `timestamptz` defaulting to `now()`.

| Table | Columns | Constraints and indexes | Notes |
|---|---|---|---|
| `crisis_requests` | `id`, `raw_text`, `created_at`, `updated_at`, `extraction` JSONB, `urgency_analysis` JSONB, `urgency_score` int (not null), `urgency_level` (not null), `need_type`, `latitude`, `longitude`, `user_feedback` JSONB, `dispatcher_feedback` JSONB, `status` enum (new, in_progress, dispatched, resolved, invalid) | `ix_crisis_requests_queue` (status, urgency_score DESC, created_at) serves the filtered queue and status filters; partial `ix_crisis_requests_queue_active` (urgency_score DESC, created_at) WHERE status IN (new, in_progress) serves the default queue the dashboard calls; both match the queue's ORDER BY so Postgres stops at LIMIT without sorting; indexes on `need_type`, `urgency_level`, (`latitude`, `longitude`) and `created_at` | The five real columns copy values that also sit in the JSONB payloads; `submit_crisis_request` writes both from the same objects. The two feedback JSONB columns are unused. Only new and in_progress are ever set |
| `resources` | `id`, `resource_type` enum (medical … other), `provider_name`, `quantity_available`, `latitude`, `longitude`, `location_name`, `availability_status` enum, `created_at`, `last_updated` | `CHECK (quantity_available >= 0)`; indexes on `resource_type`, `availability_status`, (`resource_type`, `availability_status`), (`latitude`, `longitude`) | `availability_status` is never updated |
| `dispatch_logs` | `id`, `request_id` FK, `resource_id` FK (both ON DELETE CASCADE), `dispatched_quantity`, `dispatched_at`, `notes` | `CHECK (dispatched_quantity > 0)`; indexes on `request_id`, `resource_id`, `dispatched_at` | |
| `feedback_user` | `id`, `request_id` FK, `is_correct`, `corrected_text`, `created_at` | FK to `crisis_requests` | |
| `feedback_dispatcher` | `id`, `request_id` FK, `extraction_rating`, `matching_rating`, `comment`, `created_at` | FK to `crisis_requests` | |

Enums are stored by value (`in_progress`), the same strings the API returns (`enum_values` in
`models/crisis.py` is passed as SQLAlchemy's `values_callable`).
Seed data: 33 resources (medical, food, water, shelter, rescue only), with ids from
`seed_id(provider_name)`.

```mermaid
erDiagram
  crisis_requests ||--o{ dispatch_logs : has
  resources ||--o{ dispatch_logs : has
  crisis_requests ||--o{ feedback_user : has
  crisis_requests ||--o{ feedback_dispatcher : has
```

## Known gaps

| Gap | Phase |
|---|---|
| No automated tests; `tests/test_distance.py` imports a module that doesn't exist; no CI | 2 |
| Dispatch doesn't validate zero and negative quantities (the CHECK constraint turns them into a 500); `top_n`/`limit` unbounded (negative `limit` is a 500); feedback returns 201 on failure | 3 |
| Messages with two or more location candidates crash extraction (500) | 3 |
| Location resolved twice; synchronous Nominatim call blocks the event loop; user text sent to a third party | 3 |
| Matching includes zero-stock and UNAVAILABLE resources; no radius cap; nondeterministic ties | 3 |
| spaCy model loaded twice; `/api/v1/health` checks nothing; tracebacks when `DEBUG=true` (default is now false); `samarthansathi.log` written to the working directory | 3 |
| Dead and debug code (`direct-check`, shadowed preview stub, unused validator and schemas) | 3 |
| Frontend contract bugs: dispatcher feedback hits a missing route; urgency level compared against `'U1'` instead of `'U1 - Critical'` | 3 |
| NLP accuracy unmeasured; substring matching; semantic fallback skipped when no keyword matches; Hinglish locations and quantities missed | 4 |
| Not deployed | 5 |
| Requests never reach a fulfilled state; partial fulfilment is display-only; no resource management | 6 |
| No auth or roles; queue doesn't update live | 7 |
| Intake is a dashboard form only (no public page, Telegram or WhatsApp) | 8 |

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
