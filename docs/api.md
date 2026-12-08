# API

Accurate to the current code. Later phases update this file when the contract changes.

- Base URL (local): `http://localhost:8000`. Business routes are under `/api/v1`.
- Database: PostgreSQL (see `docs/architecture.md`).
- Auth: **none on any route** (Phase 7).
- Content type: JSON. FastAPI's interactive docs are at `/docs` and `/redoc`.
- Errors (ADR 0014): every error the app raises is `{"detail": "<message>"}` with a string message.
  422 keeps FastAPI's standard shape, `{"detail": [{"loc", "msg", "type", ...}]}`. An unexpected
  error is always `500 {"detail": "Internal server error"}`; the traceback is logged, never sent.
  A 2xx always means the action happened.

Handlers are named as `file → function`, relative to `backend/app/`.

## Routes

| Method | Path | Handler | Request | Response | Status codes | Notes |
|---|---|---|---|---|---|---|
| GET | `/` | `main.py → root` | — | `{message, docs, health}` | 200 | — |
| GET | `/health` | `api/health.py → health_check` | — | `{status: "healthy", dependencies: {spacy: "loaded", database: "connected"}}` | 200, 503 | Checks that the spaCy model is loaded and the database answers `SELECT 1`. 503 body: `{"detail": "Unhealthy: spacy, database"}` (only the failing ones; the cause is logged, not returned) |
| GET | `/api/v1/health` | `api/health.py → health_check` | — | same | 200, 503 | The same function as `/health`. The frontend calls this path; Phase 3B moves it to `/health` and this path is then removed |
| POST | `/api/v1/requests/preview` | `api/routes/preview.py → preview_crisis_request` | `CrisisRequestCreate` | `RequestPreviewResponse` | 200, 400, 422 | Runs the pipeline in a worker thread; stores nothing |
| POST | `/api/v1/requests/submit` | `api/routes/requests.py → submit_crisis_request` | `CrisisRequestCreate` | `CrisisRequestResponse` | 201, 400, 422 | `confirmed` and `preview_id` are accepted but ignored; the pipeline runs again |
| GET | `/api/v1/requests/queue` | `api/routes/requests.py → get_crisis_queue` | query `status_filter` (RequestStatus, optional), `limit` (1–200, default 50) | `CrisisRequestQueueItem[]` | 200, 422 | Sorted by `urgency_score` desc, then `created_at` asc. Default filter: NEW and IN_PROGRESS. `dispatched_quantity` is always 0 |
| GET | `/api/v1/requests/{request_id}` | `api/routes/requests.py → get_crisis_request` | path UUID | `CrisisRequestResponse` | 200, 404, 422 | Not used by the frontend |
| GET | `/api/v1/requests/{request_id}/matches` | `api/routes/requests.py → get_resource_matches` | path UUID; query `top_n` (1–20, default 3) | `ResourceMatchResponse[]` | 200, 400, 404, 422 | Reads `need_type`, `latitude`, `longitude` and `urgency_level` from the indexed columns. 400 when the request has no need type or coordinates. Skips resources with no stock or marked UNAVAILABLE, and anything further than 60 km (`MAX_MATCH_RADIUS_KM`, the same at every urgency level; ADR 0015). Order: score desc, distance asc, resource id |
| POST | `/api/v1/requests/{request_id}/dispatch/{resource_id}` | `api/routes/requests.py → dispatch_resource` | path UUIDs; query `quantity` (> 0, default: the request's extracted quantity, else 1), `notes` (str) | `DispatchResponse` | 201, 404, 409, 422 | 404: unknown request or unknown resource. 409: the resource has less stock than `quantity`. Logs a `resource_dispatched` event. Never sets RESOLVED or updates `availability_status` (Phase 6) |
| POST | `/api/v1/feedback/user` | `api/routes/feedback.py → submit_user_feedback` | `UserFeedbackSubmit` | `{success: true}` | 201, 404, 422 | 404 for an unknown `request_id` |
| POST | `/api/v1/feedback/dispatcher` | `api/routes/feedback.py → submit_dispatcher_feedback` | `DispatcherFeedbackSubmit` | `{success: true}` | 201, 404, 422 | Same. The frontend calls a nonexistent route instead (`/requests/{id}/dispatcher-feedback`, fixed in Phase 3B) |

400 from preview and submit means the validator rejected the text; the reasons are joined into the
message: `{"detail": "Invalid crisis message: Potential spam content detected; ..."}`.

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
| `confirmed` | bool | optional, default false, ignored |
| `preview_id` | string | optional, ignored |

**`EntityExtraction`**: `need_type`, `need_type_confidence`, `quantity`, `quantity_confidence`,
`location`, `location_confidence`, `location_alternatives` (list of objects), `latitude`,
`longitude`, `contact` (E.164), `affected_count` (string, e.g. `"20 families"`),
`overall_confidence`, `flags` (list of strings). All optional; confidences are 0–1.

**`UrgencyAnalysis`**: `score` (0–100), `level` (string, e.g. `"U1 - Critical"`), `reasoning`
(list of strings), `confidence` (0–1), `flags` (list of strings, optional).

**`RequestPreviewResponse`**: `preview_id`, `raw_text`, `extraction`, `urgency_analysis`, `flags`.

**`CrisisRequestResponse`**: `id`, `raw_text`, `created_at`, `updated_at`, `status`
(`new`, `in_progress`, `dispatched`, `resolved`, `invalid`), `extraction`, `urgency_analysis`.

**`CrisisRequestQueueItem`**: `id`, `raw_text`, `created_at`, `status`, `request_status` (same as
`status`), `urgency_score`, `urgency_level`, `need_type`, `location`, `dispatched_quantity`
(always 0), `urgency_analysis` (object), `extraction` (object).

**`ResourceMatchResponse`**: `resource_id`, `provider_name`, `resource_type`, `quantity_available`,
`location_name`, `distance_km`, `match_score` (0–1), `is_partial_fulfillment`,
`fulfillment_ratio` (0–1), `reasoning` (list of strings).

**`DispatchResponse`**: `dispatch_id`, `request_id`, `resource_id`, `quantity_dispatched`,
`resource_provider`, `dispatched_at`, `notes`, `message`.

**`UserFeedbackSubmit`**: `request_id` (UUID), `is_correct` (bool), `corrected_text` (optional).

**`DispatcherFeedbackSubmit`**: `request_id` (UUID), `extraction_rating` (1–5, optional),
`matching_rating` (1–5, optional), `comment` (optional).

## Frontend usage

`frontend/src/api/client.js` calls: preview, submit, queue, matches, dispatch, feedback/user,
`/api/v1/health`, and (by mistake) `/requests/{id}/dispatcher-feedback`. It never calls
`GET /requests/{id}` or `POST /feedback/dispatcher`.

The frontend's client already reads `detail` first, so string messages show as they are. The
structured 400 `reasons` list it used to render is gone; it shows the joined message instead.
