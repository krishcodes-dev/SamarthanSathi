# 0010. Ship a resume-ready v1 after Phase 5

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D10

## Context

The job search is active. A live link with honest numbers is worth more now than a complete product
later.

## Decision

Phases 0–5 produce a deployed v1: runs on PostgreSQL, tested, correct, NLP measured, live with an
honest README. Lifecycle, auth, live updates and intake channels (Phases 6–8) come after.

## Consequences

- v1 has no auth, so Phase 5 adds demo safety: rate limiting on writes, a nightly data reset and a
  "public demo" banner.
- Some Phase 6+ work (for example lifecycle-aware dispatch) revisits earlier decisions such as
  ADR 0004.

## Alternatives considered

- **Build everything before deploying:** longer time to a usable link.
