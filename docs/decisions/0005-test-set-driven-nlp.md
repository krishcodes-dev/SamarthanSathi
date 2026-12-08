# 0005. NLP changes are driven by a labelled test set

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D5, Phase 4

## Context

Extraction and urgency are hand-written rules (`backend/app/services/extraction.py`, `urgency.py`)
with substring keyword matching. There is no labelled data and no accuracy figure. The repo's own
print scripts disagree with their expected labels in 5 of 12 urgency cases. Known failures include a
typo'd ambulance request scored U5, and unrelated words such as "deadline" triggering U1.

## Decision

Build a labelled dataset first (about 150 messages, split into a dev set and a frozen test set,
with urgency labelled by Krish), add `make eval`, record a baseline, then fix rules against the dev
set only. Report the frozen test set once at the end. Whether an ML or LLM tier is worth adding is
decided in a new ADR after Phase 4, based on those numbers.

## Consequences

- Every NLP change has a measurable effect, including the critical-miss rate (true U1/U2 predicted
  as U4/U5).
- Labelling takes Krish's time before any fixes land.
- The README can only quote numbers from the frozen test set.

## Alternatives considered

- **Fix rules by inspection:** fast, but unmeasured; every fix risks regressions elsewhere.
- **Switch to an LLM straight away:** per-message cost, latency and a network dependency, with no
  baseline to show it's better.
