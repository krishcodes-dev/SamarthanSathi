# 0024. Dispatch locks the request, then the resource

- **Status:** Accepted
- **Date:** 2026-12-10
- **Gameplan ref:** D4, Phase 6.3 (revisits ADR 0004). Amended in the Phase 6A fixups: two
  request rows, in id order.

## Context

Until Phase 6 a dispatch locked only the resource row (`SELECT … FOR UPDATE` with the
`quantity_available >= :n` predicate, ADR 0004). It read the request without a lock and then set
its status, which was harmless while status only went NEW → IN_PROGRESS.

From Phase 6 a dispatch also updates the request: `fulfilled_quantity` goes up, and the request may
become FULFILLED. A status action (cancel, close, duplicate) changes the same row. Without a lock on
the request:

- two dispatches read the same `fulfilled_quantity` and both write their own sum (a lost update);
- a dispatch can read NEW, a cancel commits, and the dispatch still logs against a cancelled
  request.

The new concurrency tests show both: with the request lock removed from `dispatch_resource`, all
15 rounds of the three new tests fail, while the original stock test still passes.

So a dispatch now holds two row locks, and two row locks taken in different orders by two
transactions can deadlock: each holds one and waits for the other, until PostgreSQL kills one with
`40P01 deadlock detected`.

## Decision

Keep pessimistic row locks, and take them in one fixed order everywhere:

1. **Request rows first**, each with `SELECT … FOR NO KEY UPDATE` (`lock_request` in
   `api/routes/requests.py`). Every path that changes a request starts here: dispatch and
   `POST /requests/{id}/status`. **When a path needs two request rows, it locks them in id order,
   lower UUID first.** Today only marking a duplicate does: it locks the request and its
   `duplicate_of` target, because the target must not itself be a duplicate, and that check is
   only true while the target can't change.
2. **Then the resource**, with `SELECT … FOR UPDATE WHERE quantity_available >= :n`, as in
   ADR 0004. Only dispatch takes it.

Status actions lock only requests. Nothing locks a resource and then a request.

**Why this rules out deadlocks.** A deadlock needs a cycle: A holds X and waits for Y while B holds
Y and waits for X. With one order, a transaction only ever waits for a lock that comes *later* in
the order than every lock it holds. A transaction holding a request lock may wait for a resource
lock; one holding a resource lock already holds its request lock and waits for nothing more. No
one holding a resource ever waits for a request, so the cycle can't close. (Any single order would
do this. What matters is that every path uses the same one.)

The same argument covers two request rows: order all locks as (every request, by id), then
(the resource). Marking A and B as duplicates of each other at once locks the lower id first in
both transactions, so the second waits for that row before it holds anything, and the two run
one after the other: the first succeeds, the second sees its target is now a duplicate and gets a
422 (`test_crossed_duplicates_never_both_succeed`). A dispatch holds one request and waits only
for a resource; a duplicate action holds requests and waits only for a request with a higher id,
never for a resource; so no wait ever points back down the order, and no cycle can form.
Without the target lock, both of those crossed actions succeeded (checked by removing it).

**Why the request comes first.** The dispatch has to read the request before it can lock the
resource: it checks the request is still open, and the default quantity is the remaining need,
which is only stable while the request is locked. That quantity is in the resource lock's
predicate.

**Why `FOR NO KEY UPDATE` on the request.** It blocks every other change to the row, as
`FOR UPDATE` would, but not the `FOR KEY SHARE` lock a foreign-key check takes on the row it points
at. Inserting a dispatch log, a feedback row or a `duplicate_of` link therefore never waits on a
locked request. With `FOR UPDATE`, two dispatchers marking requests A and B as duplicates of each
other at once would each hold one request and wait on the other's FK check: a deadlock outside the
order above. PostgreSQL's own `UPDATE` of non-key columns takes this same lock.

**Why pessimistic locks still fit.** Contention is tiny (a few dispatchers, a few requests each),
the transaction is short (two indexed lookups, three inserts, two updates), and the lock gives
each dispatch a consistent view of both rows without retry code. The alternatives below get
harder now that two rows change together.

## Consequences

- Dispatches to the same request run one at a time, as dispatches from the same resource already
  did. At this scale that costs nothing measurable; the concurrency suite takes about 4 seconds
  for 21 tests.
- A dispatch that waits for a cancel sees the committed status and returns 409, so nothing is
  logged against a cancelled request (`test_no_dispatch_lands_after_a_cancel`).
- `fulfilled_quantity` always equals the sum of the request's dispatch logs, and a request becomes
  FULFILLED exactly once (`test_many_resources_fill_one_request_exactly_once`).
- Any new path that changes a request and a resource (Phase 6B's resource edits, Phase 8's
  intake) must take the locks in this order, or touch only one of the two. Checking the order is
  part of reviewing any such change; `test_crossed_dispatches_never_deadlock` catches a 40P01 that
  reaches a dispatch.
- `populate_existing` on the request lock: after waiting, the session uses the row as the other
  transaction committed it, not a copy it already held.

## Alternatives considered

- **Atomic `UPDATE … RETURNING` on both rows** (ADR 0004's alternative): two statements with
  conditions in their `WHERE`, no explicit lock. The status check, the default quantity and the
  automatic transitions would have to move into SQL, or a second statement could disagree with the
  first. Harder to read and to extend.
- **Optimistic concurrency (a version column, retry on conflict):** retry loops in every write
  path, for contention we don't have.
- **`SERIALIZABLE` isolation:** correct, but every conflict becomes a `40001` the code must retry,
  and it says less about *why* the code is safe than a fixed lock order does.
- **Lock the resource first:** equally deadlock-free if every path did it, but the resource lock
  needs the quantity, which needs the locked request (above).
