# 0025. Request lifecycle, quantities and audit events

- **Status:** Accepted
- **Date:** 2026-12-10
- **Gameplan ref:** Phase 6.1, 6.2, 6.5

## Context

Before Phase 6 a request could only be NEW or IN_PROGRESS; three more enum values
(`dispatched`, `resolved`, `invalid`) existed but no code set them. A request couldn't be
finished, cancelled or marked as a repeat, and the quantity it asked for lived only inside the
extraction JSON. Nothing recorded who changed what.

## Decision

**States.** NEW, IN_PROGRESS, FULFILLED, CLOSED, CANCELLED, DUPLICATE. The allowed changes are one
table, `TRANSITIONS` in `services/lifecycle.py`, checked by `check_transition` (plain values) and
applied by `change_status`, which every route uses. Each pair is automatic (a side effect of a
dispatch), manual (`POST /requests/{id}/status`) or both; anything else is a 409 naming both
states. A missing reason, a missing or self-referencing `duplicate_of`, one that names no
request, or one that names a request that is itself a duplicate is a 422. The table is in
`docs/api.md`.

**A duplicate points at an original.** The `duplicate_of` target must not be a duplicate itself;
the 422 names the request it repeats, so the dispatcher can point at that one instead. Without
this rule, A → B and then B → A both succeeded and both messages left the queue. Because a
target is never a duplicate, and a duplicate is final, no chain of duplicates can loop. The check
runs with both rows locked, in id order (ADR 0024), so the same pair sent the other way round at
the same moment can't both pass.

**FULFILLED by hand only when the quantity is unknown.** When the request says how many units it
needs, the dispatches decide when it's met; a dispatcher can still cancel it. When it doesn't,
only a person can say it's done.

**Quantities are columns.** `requested_quantity` (null when the message gives none, CHECK > 0) is
written on submit from the extraction; `fulfilled_quantity` (CHECK >= 0) is updated in the
dispatch transaction under the request's lock (ADR 0024). The remaining need is computed
(`CrisisRequest.remaining_quantity`), never stored. An explicit dispatch quantity may exceed it.

**The reason and the duplicate link are columns too** (`status_reason`, `duplicate_of`), because
they describe the request's current state and Phase 6C's detail page shows them. A CHECK keeps
`duplicate_of` set exactly when the status is `duplicate`, and another forbids a request pointing
at itself.

**Audit events.** One table, `audit_events`: `occurred_at`, `actor` (null until Phase 7),
`action`, `entity_type`, `entity_id`, and `changes` (`{before, after}`, JSONB). Every dispatch
(`dispatched`) and every status change, automatic ones included (`status_changed`, with
`automatic: true|false`), adds its rows in the same transaction as the change, so a rolled-back
change leaves no event. It never holds the message text. The id is a sequence, not a UUID: the
events of one dispatch share `occurred_at` (PostgreSQL's `now()` is the transaction start), and the
id still orders them as they were written. No foreign key on `entity_id`, so Phase 6B can audit
resources in the same table.

**Migration 0004** converts the enum with a new type and `USING` (PostgreSQL can't drop enum
values), recreating the partial queue index, whose `WHERE` names enum values. The downgrade maps
back and is lossy (fulfilled → in_progress, closed → resolved, cancelled and duplicate → invalid;
quantities, reasons, links and audit events are dropped).

## Consequences

- The queue, matches and dispatch read quantities and filters from columns only (ADR 0003). The
  queue item still carries the two JSON payloads, typed, for display: the place name, contact,
  flags and reasoning have no columns.
- Requests can now leave the default queue: a dispatch that meets the need removes it, so the
  dashboard keeps the card until the dispatcher feedback is done.
- Until Phase 7 the status action is a public write on a demo, like dispatch (known gap; the
  nightly reset, which also empties `audit_events`, limits the damage).
- Every new write path must go through `change_status` and add its audit events in its own
  transaction.

## Alternatives considered

- **Reason and duplicate link only in the audit event:** the current reason would then need a
  query over the history. Kept in both: the column is the state, the event is the history.
- **Allow manual FULFILLED whenever the dispatcher says so:** it would let a request with a known
  shortfall look finished. Cancel covers "no longer needed".
- **A UUID or timestamp-ordered audit id:** events of one transaction would have no stable order.
- **Stored `remaining_quantity`:** a third number to keep in step; it's one subtraction.
