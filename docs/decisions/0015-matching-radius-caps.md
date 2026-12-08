# 0015. One radius cap in matching

- **Status:** Accepted (value unmeasured; revisit with dispatch data)
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 3.4, D11

## Context

Matching scores distance linearly down to 0 at 20 km (`MAX_EFFECTIVE_DISTANCE_KM`), then weights
distance against quantity by urgency level (U1 80/20 … U5 20/80). Past 20 km a resource still
scores on quantity alone, so at U5 a depot in Delhi (about 1,150 km away) scored 0.8 and ranked
above nearby stock (investigation report §6.4). Nothing stopped resources in another city being
offered.

## Decision

One maximum distance for every urgency level: `MAX_MATCH_RADIUS_KM = 60` in
`app/services/matching.py`. A resource further away than that isn't offered at all.

- **Why 60 km:** it keeps matches inside the Mumbai region (the city, Thane, Navi Mumbai and the
  nearer suburbs) and excludes other cities. Pune, the nearest, is about 120 km away.
- **Why the same cap at every level:** the distance weight already ranks nearby resources first at
  high urgency (U1 weights distance at 80%). The cap only has to rule out absurd matches, not do the
  ranking.

Distances are straight-line (haversine), not road distance.

## Consequences

- No more cross-city matches. Tests (`tests/test_matching.py`): 0.5 km inside and outside the cap at
  every level; Pune and Delhi aren't matched at any level; a U1 request in South Mumbai (Colaba)
  still matches a resource about 35 km north; an unknown level uses the same cap.
- `test_critical_far_away_scores_at_the_floor` (U1 still offers resources 22–29 km away, scored on
  quantity alone) passes unchanged.
- The value is judgement, not measurement. Phase 6 (dispatch history) or real usage should replace
  it with distances dispatchers actually accept.

## Alternatives considered

- **A cap per urgency level that grows as urgency falls (U1 30, U2 40, U3 50, U4 75, U5 100 km):**
  the first version of this ADR, rejected in the Phase 3A review. A smaller cap at U1 could return
  no match for the most critical requests, which is the worst place to return nothing. And it
  duplicated work the distance weight already does.
- **No cap, rely on the 20 km distance score:** beyond 20 km resources still rank on quantity, which
  is how Delhi scored 0.8.
- **Road distance or travel time (routing API):** more accurate, but needs a paid or rate-limited
  service; out of scope until the numbers justify it.
