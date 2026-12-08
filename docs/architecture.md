# Architecture

This describes the system **as it is today** (commit `516bd31` plus Phase 0 formatting), followed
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
| Database | `core/database.py`, `models/` | Async SQLAlchemy 2.0. Tables created by `create_all` at startup. Runs on SQLite only today |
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
  SB --> DB[("crisis_requests<br/>JSON extraction + urgency")]
  UI -->|GET /requests/queue| Q["queue route<br/>ORDER BY json_extract (SQLite only)"] --> DB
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

The dispatch lock was shown to prevent double-dispatch on PostgreSQL (20 concurrent requests
against stock 5: exactly 5 succeeded). On SQLite `FOR UPDATE` is ignored.

### Data model

| Table | Columns | Notes |
|---|---|---|
| `crisis_requests` | `id` (GUID), `raw_text`, `created_at`, `updated_at`, `extraction` JSON, `urgency_analysis` JSON, `user_feedback` JSON, `dispatcher_feedback` JSON, `status` enum (NEW, IN_PROGRESS, DISPATCHED, RESOLVED, INVALID) | Urgency score and need type live inside JSON. The two feedback JSON columns are unused. Only NEW and IN_PROGRESS are ever set. Status is indexed twice |
| `resources` | `id` (GUID), `resource_type` enum (medical, food, water, shelter, rescue, transport, blankets, other), `provider_name`, `quantity_available`, `latitude`, `longitude`, `location_name`, `availability_status` enum, `created_at`, `last_updated` | No check on `quantity_available >= 0`. `availability_status` is never updated |
| `dispatch_logs` | `id`, `request_id` FK, `resource_id` FK (both ON DELETE CASCADE), `dispatched_quantity`, `dispatched_at`, `notes` | No check on `dispatched_quantity > 0` |
| `feedback_user` | `id` String(36), `request_id` String(36) FK, `is_correct`, `corrected_text`, `created_at` | FK type doesn't match the UUID primary key on Postgres |
| `feedback_dispatcher` | `id` String(36), `request_id` String(36) FK, `extraction_rating`, `matching_rating`, `comment`, `created_at` | Same FK type problem |

`GUID` (`models/crisis.py`) maps to UUID on Postgres and CHAR(36) elsewhere. Enums are stored by
name. Seed data: 33 resources (medical, food, water, shelter, rescue only).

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
| Doesn't run on Postgres: missing `asyncpg`, `CORS_ORIGINS` format in `.env.example`, String-vs-UUID FKs, `GUID` breaks multi-row inserts, SQLite-only `json_extract` in the queue sort | 1 |
| No migrations (`create_all` at startup); sortable fields live inside JSON | 1 |
| spaCy model install via `spacy download` returns 404 | 1 |
| No automated tests; `tests/test_distance.py` imports a module that doesn't exist; no CI | 2 |
| Dispatch accepts zero and negative quantities; `top_n`/`limit` unbounded; feedback returns 201 on failure | 3 |
| Messages with two or more location candidates crash extraction (500) | 3 |
| Location resolved twice; synchronous Nominatim call blocks the event loop; user text sent to a third party | 3 |
| Matching includes zero-stock and UNAVAILABLE resources; no radius cap; nondeterministic ties | 3 |
| spaCy model loaded twice; `/api/v1/health` checks nothing; tracebacks with `DEBUG=True` (the default) | 3 |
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
