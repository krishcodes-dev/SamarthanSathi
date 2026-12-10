# 0004. Pessimistic row locks for dispatch

- **Status:** Accepted; revisited in ADR 0024 (Phase 6: the request is locked first, then the resource)
- **Date:** 2026-12-08
- **Gameplan ref:** D4, Phase 6

## Context

Two dispatchers can try to send the same resource at once. The dispatch route
(`backend/app/api/routes/requests.py`) selects the resource with `.with_for_update()` and the
predicate `quantity_available >= quantity`, then decrements and commits. On PostgreSQL READ
COMMITTED, the second transaction waits for the row lock and then re-checks the predicate against
the updated row, so it finds nothing and returns 409. This was measured against a throwaway
PostgreSQL: with stock 5 and 20 concurrent single-unit dispatches, exactly 5 succeeded. The same
steps without the lock dispatched 10 units from a stock of 5.

## Decision

Keep the pessimistic row lock with the quantity predicate inside the locked `SELECT`. Revisit in
Phase 6, when dispatch also updates the request row (partial fulfilment), and lock rows in a fixed
order then to avoid deadlocks.

## Consequences

- Correct on PostgreSQL; a no-op on SQLite, which is another reason for ADR 0001.
- Concurrent dispatches of the same resource serialise; fine at this scale.
- Needs a concurrency test (Phase 2) so the guarantee can't silently regress.
- Input validation must still reject `quantity <= 0` (Phase 3); the lock doesn't cover that.

## Alternatives considered

- **Atomic `UPDATE resources SET quantity_available = quantity_available - :n WHERE id = :id AND
  quantity_available >= :n RETURNING ...`:** one statement, no explicit lock, works on any database.
  Simpler, but harder to extend once dispatch must also read and update the request in the same
  transaction. Reconsider in Phase 6.
- **Optimistic concurrency (version column, retry on conflict):** more code and retry logic for no
  benefit at this contention level.
- **A database CHECK constraint alone:** prevents negative stock but not the lost-update race on
  absolute writes.
