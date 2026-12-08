# 0015. A radius cap per urgency level in matching

- **Status:** Accepted (values unmeasured; revisit with dispatch data)
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 3.4, D11

## Context

Matching scores distance linearly down to 0 at 20 km (`MAX_EFFECTIVE_DISTANCE_KM`), then weights
distance against quantity by urgency level (U1 80/20 … U5 20/80). Past 20 km a resource still
scores on quantity alone, so at U5 a depot in Delhi (about 1,150 km away) scored 0.8 and ranked
above nearby stock (investigation report §6.4). Nothing stopped resources in another city being
offered.

## Decision

Each urgency level has a maximum distance, `MAX_RADIUS_KM` in `app/services/matching.py`. A
resource further away than the cap for the request's level isn't offered at all.

| Level | Cap | Reason |
|---|---|---|
| U1 Critical | 30 km | Any resource in the city (roughly centre to either end) is offered, nothing beyond it. Critical cases need the nearest help; the distance weight already ranks it first. |
| U2 High | 40 km | The whole city plus the nearest suburbs (Thane, the edge of Navi Mumbai). |
| U3 Medium | 50 km | The inner metropolitan region (Thane, Navi Mumbai). |
| U4 Low | 75 km | The outer region (Kalyan, Vasai-Virar, Panvel); a longer drive is acceptable when time matters less. |
| U5 Minimal | 100 km | Anywhere in the region for bulk supplies, but never another city: Pune is about 120 km in a straight line. |

An unknown or missing level uses the U4 cap, the same fallback as the weight profiles.

The caps grow as urgency falls. For urgent cases only nearby help is useful. For low urgency there's
time to bring bulk stock from further out.

The distances are straight-line (haversine), not road distance.

## Consequences

- No more cross-city matches; each value has a test that a resource 0.5 km inside the cap is offered
  and one 0.5 km outside isn't (`tests/test_matching.py`).
- An existing test pinned a lower bound: `test_critical_far_away_scores_at_the_floor` expects U1
  to still offer medical resources 22–29 km away. A U1 cap below about 29 km would have contradicted
  it, so 30 km also preserves that behaviour.
- A critical request with nothing within 30 km now gets an empty list. That is a signal to escalate
  rather than send something an hour away; the dashboard should say so (Phase 3B).
- The values are judgement, not measurement. Phase 6 (dispatch history) or real usage should
  replace them with distances that dispatchers actually accept.

## Alternatives considered

- **One cap for every level (e.g. 50 km):** simpler, but it ignores that a critical case and a
  low-priority bulk request tolerate very different travel.
- **Smaller caps for urgent levels (e.g. U1 10 km):** would hide the only resources in the north
  of the city from a critical request in the south, and broke the existing floor test.
- **Road distance or travel time (routing API):** more accurate, but needs a paid or rate-limited
  service; out of scope until the numbers justify it.
