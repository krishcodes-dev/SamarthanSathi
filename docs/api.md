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
- Rate limits (ADR 0023): per client IP per minute, preview 30, submit 10, dispatch 30, and 10 for
  the two feedback routes together. Over the limit: `429 {"detail": "Too many requests: …"}` with a
  `Retry-After` header in seconds. Read routes are not limited.

Handlers are named as `file → function`, relative to `backend/app/`.

## Routes

| Method | Path | Handler | Request | Response | Status codes | Notes |
|---|---|---|---|---|---|---|
| GET | `/` | `main.py → root` | — | `{message, docs, health}` | 200 | — |
| GET | `/health` | `api/health.py → health_check` | — | `{status: "healthy", dependencies: {spacy: "loaded", database: "connected"}}` | 200, 503 | Checks that the spaCy model is loaded and the database answers `SELECT 1`. 503 body: `{"detail": "Unhealthy: spacy, database"}` (only the failing ones; the cause is logged, not returned) |
| GET | `/health/live` | `api/health.py → liveness` | — | `{status: "alive"}` | 200 | Render's health check (ADR 0022 amendment): no database call, so its probe every few seconds doesn't keep Neon awake. Not in the OpenAPI schema, not rate-limited |
| POST | `/api/v1/requests/preview` | `api/routes/preview.py → preview_crisis_request` | `CrisisMessage` | `RequestPreviewResponse` | 200, 400, 422, 429 | Runs the pipeline in a worker thread; stores nothing |
| POST | `/api/v1/requests/submit` | `api/routes/requests.py → submit_crisis_request` | `CrisisRequestCreate` | `CrisisRequestResponse` | 201, 400, 422, 429 | The pipeline runs again, then the reporter's `corrections` (if any) are applied: the stored extraction, urgency and indexed columns hold the corrected values, and `reporter_corrections` keeps the originals (ADR 0017). 422 for an invalid correction |
| GET | `/api/v1/requests/queue` | `api/routes/requests.py → get_crisis_queue` | query `status_filter` (RequestStatus, optional), `limit` (1–200, default 50) | `CrisisRequestQueueItem[]` | 200, 422 | Sorted by `urgency_score` desc, then `created_at` asc. Default filter: NEW and IN_PROGRESS. `dispatched_quantity` is always 0. `extraction` and `urgency_analysis` are the stored JSON payloads (typed `object`) until Phase 6 |
| GET | `/api/v1/requests/{request_id}` | `api/routes/requests.py → get_crisis_request` | path UUID | `CrisisRequestResponse` | 200, 404, 422 | Not used by the frontend |
| GET | `/api/v1/requests/{request_id}/matches` | `api/routes/requests.py → get_resource_matches` | path UUID; query `top_n` (1–20, default 3) | `ResourceMatchResponse[]` | 200, 400, 404, 422 | Reads `need_type`, `latitude`, `longitude` and `urgency_level` from the indexed columns. 400 when the request has no need type or coordinates. Skips resources with no stock or marked UNAVAILABLE, and anything further than 60 km (`MAX_MATCH_RADIUS_KM`, the same at every urgency level; ADR 0015). Order: score desc, distance asc, resource id |
| POST | `/api/v1/requests/{request_id}/dispatch/{resource_id}` | `api/routes/requests.py → dispatch_resource` | path UUIDs; query `quantity` (> 0, default: the request's extracted quantity, else 1), `notes` (str) | `DispatchResponse` | 201, 404, 409, 422, 429 | 404: unknown request or unknown resource. 409: the resource has less stock than `quantity`. Logs a `resource_dispatched` event. Never sets RESOLVED or updates `availability_status` (Phase 6) |
| POST | `/api/v1/feedback/user` | `api/routes/feedback.py → submit_user_feedback` | `UserFeedbackSubmit` | `{success: true}` | 201, 404, 422, 429 | 404 for an unknown `request_id` |
| POST | `/api/v1/feedback/dispatcher` | `api/routes/feedback.py → submit_dispatcher_feedback` | `DispatcherFeedbackSubmit` | `{success: true}` | 201, 404, 422, 429 | Same. The dashboard posts here after a dispatch |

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

### Contract changes in Phase 3B

| Route | Before | After |
|---|---|---|
| submit | `confirmed`, `preview_id` accepted and ignored; corrections went to `/feedback/user` as a JSON string | `corrections: {need_type?, location?}` applied and stored (ADR 0017); `confirmed` and `preview_id` removed |
| preview | body `CrisisRequestCreate` | body `CrisisMessage` (`raw_text` only) |
| `/api/v1/health` | the same check as `/health` | removed (404); the dashboard calls `/health` |
| schema | — | table `reporter_corrections` (migration 0003) |

## Frontend usage

`frontend/src/api/client.ts` calls preview, submit (with `corrections` when the reporter fixed the
preview), queue, matches, dispatch, `POST /feedback/user` (on a confirmed preview),
`POST /feedback/dispatcher` and `/health` (at the server root, derived from `VITE_API_BASE_URL`).
It never calls `GET /requests/{id}`.

Request and response types come from the OpenAPI schema: `npm run gen:api` (or `make gen-api`)
writes `frontend/src/api/schema.ts`, and CI fails if the committed file is stale (ADR 0016).
Errors: the client turns any error response into an `Error` whose message is the `detail` string,
or the 422 messages joined with `; `; the dashboard shows it as is.
