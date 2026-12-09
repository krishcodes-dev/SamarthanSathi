# 0020. Emergency recall, U1 recall and over-triage

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** D5, Phase 4.3–4.4 (additive to ADR 0018, which is unchanged)

## Context

ADR 0018's headline safety number is the critical-miss rate: a gold U1/U2 message predicted U4/U5.
After the Phase 4.4 fixes it is 0/50 on dev, but that hides two failures a dispatcher cares about:
an emergency scored U3 (not a critical miss, but not near the top of the queue either), and a
routine message scored U1, which pushes a real emergency down.

## Decision

Three more rates, each reported as hits/n, for the whole set and per tag, in the on-screen summary,
the full report and the metrics-only JSON:

- **Emergency recall:** of the gold U1/U2 messages, how many were predicted U1/U2.
- **U1 recall:** of the gold U1 messages, how many were predicted U1.
- **Over-triage:** of the gold U3–U5 messages, how many were predicted U1 (lower is better).

Gold levels come from the label as written. A refused or flagged non-request is predicted U5, as in
ADR 0018.

## Consequences

- The critical-miss rate stays the gate for "don't lose an emergency"; emergency recall shows how
  many emergencies reach the top two levels, and over-triage puts a cost on scoring everything U1.
- Older metrics JSONs lack the new fields. The dev baseline was rescored from the `nlp-baseline`
  commit in a git worktree, so both committed dev JSONs have them.

## Alternatives considered

- **Replace the critical-miss rate with emergency recall:** the critical-miss rate is the number
  the gameplan gates on. The new rates add detail; they don't redefine the gate.
- **Over-triage as gold U3–U5 predicted U1/U2:** U2 still waits behind every U1. Predicted U1 is
  the failure that takes the top of the queue.
