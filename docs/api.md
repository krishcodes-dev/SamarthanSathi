# API

Accurate to the current code. Later phases update this file when the contract changes.

- Base URL (local): `http://localhost:8000`. Business routes are under `/api/v1`.
- Auth: **none on any route** (Phase 7).
- Content type: JSON. FastAPI's interactive docs are at `/docs` and `/redoc`.
- Errors: FastAPI's default `{"detail": ...}`. `detail` is a string on some routes, an object on
  others, and a list of validation errors on 422. Unhandled errors return 500 (plain text).

## Routes

| Method | Path | Handler | Request | Response | Status codes | Known issues |
|---|---|---|---|---|---|---|
| GET | `/` | `app/main.py:80` | — | `{message, docs, health}` | 200 | — |
| GET | `/health` | `app/api/health.py:15` | — | `{status, dependencies: {spacy, database}}` | 200, 503 | 503 `detail` includes the raw database exception text |
| GET | `/api/v1/health` | `app/api/routes/health.py:6` | — | `{status: "ok", service}` | 200 | Checks nothing. This is the one the frontend calls |
| POST | `/api/v1/requests/direct-check` | `app/api/__init__.py:16` | — | `{status: "ok"}` | 200 | Debug leftover (Phase 3) |
| POST | `/api/v1/requests/preview` | `app/api/routes/preview.py:17` | `CrisisRequestCreate` | `RequestPreviewResponse` | 200, 400, 422, 500 | 500 when a message has 2+ location candidates. A second, unreachable stub for this path exists at `requests.py:37` |
| POST | `/api/v1/requests/submit` | `app/api/routes/requests.py:50` | `CrisisRequestCreate` | `CrisisRequestResponse` | 201, 400, 422, 500 | Same 500 as preview. `confirmed` and `preview_id` are accepted but ignored; the pipeline runs again |
| GET | `/api/v1/requests/queue` | `app/api/routes/requests.py:122` | query `status_filter` (RequestStatus, optional), `limit` (int, default 50) | `CrisisRequestQueueItem[]` | 200, 422 | Sort uses SQLite-only `json_extract` (500 on Postgres). Default filter: NEW and IN_PROGRESS. `limit` unbounded. `dispatched_quantity` is always 0 |
| GET | `/api/v1/requests/{request_id}` | `app/api/routes/requests.py:183` | path UUID | `CrisisRequestResponse` | 200, 404, 422 | Not used by the frontend |
| GET | `/api/v1/requests/{request_id}/matches` | `app/api/routes/requests.py:208` | path UUID; query `top_n` (int, default 3) | `ResourceMatchResponse[]` | 200, 400, 404, 422 | 400 when the request has no coordinates or need type. Zero-stock and UNAVAILABLE resources are still returned. `top_n` unbounded (`-1` drops the last match) |
| POST | `/api/v1/requests/{request_id}/dispatch/{resource_id}` | `app/api/routes/requests.py:302` | path UUIDs; query `quantity` (int, default: the request's extracted quantity, else 1), `notes` (str) | `DispatchResponse` | 201, 404, 409, 422 | Zero and negative quantities are accepted (negative adds stock). Never sets RESOLVED or updates `availability_status`. Unknown resource returns 409, not 404 |
| POST | `/api/v1/feedback/user` | `app/api/routes/feedback.py:20` | `UserFeedbackSubmit` | `{success: bool}` | 201, 422 | Returns 201 with `success: false` on failure. Unknown `request_id` accepted on SQLite |
| POST | `/api/v1/feedback/dispatcher` | `app/api/routes/feedback.py:51` | `DispatcherFeedbackSubmit` | `{success: bool}` | 201, 422 | Same as above. The frontend calls a nonexistent route instead (`/requests/{id}/dispatcher-feedback`, 404) |

400 from preview and submit means the validator rejected the text:
`{"detail": {"error": "Invalid crisis message", "reasons": [...]}}`.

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
