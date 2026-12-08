# 0014. One error shape and real status codes

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 3.2

## Context

Before Phase 3 the API had three error shapes and some failures that looked like successes:

- validation of the message returned `400 {"detail": {"error": ..., "reasons": [...]}}`;
- feedback for an unknown request returned `201 {"success": false}`;
- dispatch to an unknown resource returned `409`, the same as insufficient stock;
- `quantity <= 0`, `limit < 0` and `top_n < 0` were accepted and failed later (a 500 from the
  `CHECK` constraint, or odd results).

## Decision

- Every error the app raises is FastAPI's `{"detail": "<message>"}` with a string message.
- Request validation errors (`422`) keep FastAPI's standard shape: `{"detail": [{"loc", "msg",
  "type", ...}]}`. Clients already know it, and it says which field failed.
- Status codes:

  | Code | When |
  |---|---|
  | `400` | The message isn't a crisis request (spam, too long, no crisis indicators); the reasons are joined into the message. A stored request without coordinates or a need type asks for matches. |
  | `404` | Unknown request (get, matches, dispatch, feedback) or unknown resource (dispatch). |
  | `409` | The resource exists but has less stock than requested. |
  | `422` | Invalid input: a malformed UUID, `quantity <= 0`, `limit` outside 1–200, `top_n` outside 1–20, a rating outside 1–5, an unknown status filter. |
  | `500` | Anything unexpected. The body is always `{"detail": "Internal server error"}`; the traceback goes to the log only (Phase 3.5). |
  | `503` | `/health` when the database or spaCy is unavailable. |

- A `2xx` always means the action happened.
- Dispatch keeps the locked `SELECT … FOR UPDATE` with the quantity predicate unchanged (ADR 0004).
  Only when it returns no row does a plain `SELECT` decide between `404` (no such resource) and
  `409` (not enough stock). The plain read doesn't take part in the decrement, so it can't
  reintroduce a race.

## Consequences

- The frontend can show `detail` directly for every non-422 error. Its client already prefers
  `data.detail`; the structured 400 `reasons` list is gone, so the form shows one joined message.
- The 404-vs-409 read costs one extra query, but only on the failure path.
- Bounds on `limit` and `top_n` are named constants in `app/api/routes/requests.py`.

## Alternatives considered

- **RFC 9457 problem details (`type`, `title`, `status`, `detail`):** more structure than one
  dashboard needs, and FastAPI's own errors would still use `detail`. Two shapes would be worse.
- **Keep the structured 400 (`reasons` list):** the only client renders it as a list, but one
  string is enough and keeps the shape uniform.
- **Check resource existence before the locked `SELECT`:** an extra query on every dispatch, and
  the resource could be deleted between the two reads anyway. Checking only after a miss is cheaper
  and just as correct.
