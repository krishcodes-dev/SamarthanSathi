# 0026. Derived availability, stock deltas, archive not delete

- **Status:** Accepted
- **Date:** 2026-12-10
- **Gameplan ref:** Phase 6.4 and 6.5

## Context

Until Phase 6B a resource had a stored `availability_status` (available, partially_available,
unavailable, dispatched) that nothing ever updated: a resource with no stock still said
"available", and matching had to check both the flag and the stock in Python. Its provider was a
free-text `provider_name`, so one organisation could appear under several spellings. Phase 6B adds
routes that let a dispatcher create and edit resources and change their stock while dispatches
run against the same rows, and dispatch history (`dispatch_logs`) went with a resource if it was
deleted (`ON DELETE CASCADE`).

## Decision

**Availability is derived, never stored.** `availability(archived_at, quantity_available)` in
`models/crisis.py`: archived if `archived_at` is set, else out of stock at 0, else available.
Responses carry it (`Resource.availability`); no column holds it, so it can't disagree with the
stock. Migration 0005 drops the column and its enum type. Matching filters archived and
out-of-stock resources in the SQL query, served by the partial index `ix_resources_matchable`
(`resource_type, quantity_available WHERE archived_at IS NULL`); Python only filters by distance
and score.

**Stock moves by signed deltas with a reason.** `POST /resources/{id}/stock {change, reason}`,
never an absolute value. It locks the resource row `FOR UPDATE`, as dispatch does, adds the
change, and refuses (409) a result below 0. A delta can't overwrite a concurrent dispatch: either
the dispatch committed first and the change applies to the stock it left, or it waits for the
change. An absolute "set stock to 40" from a form loaded a minute ago would silently undo every
dispatch since. The audit event records before, after, change and reason.

**Archive, don't delete.** `POST /resources/{id}/archive` and `/restore` set and clear
`archived_at`. There is no delete route, and `dispatch_logs.resource_id` is now
`ON DELETE RESTRICT`, so dispatch history can't vanish with a resource. Dispatch's locked SELECT
includes `archived_at IS NULL`: an archive that commits first wins, and the waiting dispatch gets
409. The resource type can't be edited (make a new resource), so a past dispatch never changes
meaning.

**Providers are rows.** A `providers` table (id, name unique ignoring case, created_at; no
contact details). Migration 0005 makes one per distinct name, with the same deterministic ids the
seed uses (ADR 0013).

**A service region.** New resources must lie in `MUMBAI_SERVICE_REGION` (`utils/geo.py`), a
bounding box around Greater Mumbai, Thane and Navi Mumbai; 422 otherwise.

**Locks** (ADR 0024 still holds): stock, edit, archive and restore lock only the resource; a
provider rename locks only the provider (`FOR NO KEY UPDATE`, which resource inserts' foreign-key
checks don't wait for); a quantity correction locks only the request. Nothing holding a resource
waits for a request, and nothing holding a provider waits for anything.

## Consequences

- The flag can't drift from the stock, and a dispatcher can't hide a resource except by archiving
  it, which is audited.
- "Partially available" is gone; nothing set it. A reserved or temporarily closed resource is
  archived and later restored.
- The matching query uses an index whose rows move in and out as stock reaches and leaves 0; with
  33 resources that costs nothing.
- Every admin write is public until Phase 7 (rate-limited; the nightly reset undoes it).
- Phase 6C builds the screens on these routes.

## Alternatives considered

- **Keep `availability_status` and update it on every stock change:** two sources of truth that
  must agree on every path, including ones written later.
- **`PUT` the absolute stock with optimistic concurrency (a version column):** safe too, but every
  stale form becomes a 409 to retry; a delta is what a dispatcher actually means ("12 more
  arrived").
- **Soft delete with `deleted_at`:** the same as archive under another name, but "deleted" rows
  that can come back confuse the history; archive says what it is.
- **Delete with `ON DELETE SET NULL` on the logs:** keeps the counts but loses which resource was
  sent.
