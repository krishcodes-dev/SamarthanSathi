# 0018. Eval harness: what is scored, and how

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** D5, Phase 4.1–4.3

## Context

ADR 0005 says NLP changes are driven by a labelled set. Phase 4A builds the measuring tools before
any labels exist, so the scoring rules must be fixed now, before anyone sees a number. Several
cases have more than one reasonable answer: a message the validator refuses, a need type the
pipeline doesn't produce, places outside the 50-landmark gazetteer, and a test set that must stay
unseen.

## Decision

- **One CSV schema for dev and test** (`backend/eval/dataset.py`, documented in
  `docs/nlp-labelling.md`). `make eval-check` checks it and explains errors in plain words. The
  harness refuses a file with any error or any blank urgency.
- **The harness runs `analyze_message`**, the submit pipeline without corrections or storage,
  with `GEOCODING_EXTERNAL_ENABLED=false` and no database connection. Same file, same numbers.
- **A refused message** (validator) is predicted as a non-request, with no need type, quantity
  or location, and urgency **U5**: it is never queued, so it gets no priority at all. A gold
  U1/U2 message that is refused therefore counts as a critical miss, and the listing says it was
  refused.
- **Need type** is scored on gold requests only. "No need type" is a prediction (`none`). Macro-F1
  averages over the classes present in the gold labels, so an empty prediction costs recall
  but doesn't add a zero-support class to the average.
- **Location** is scored on gold requests only. A gazetteer gold is hit by the same name or by
  coordinates within 1 km; `none` is hit only when nothing is extracted. Free-text gold (a place
  outside the gazetteer) is reported separately as a text match (one contains the other), because
  offline there are no coordinates to compare.
- **Quantity** is exact match on gold requests, blank equal to blank. `affected_count` and
  `other_needs` are labelled but not scored yet: the pipeline produces one need and a text
  affected count. Phase 4.4 may score them.
- **The frozen test set** is written by humans only and kept outside the repo until Phase 4.5.
  Its sha256 is recorded before it is scored. Every report records the input file's sha256, and
  `make eval SPLIT=test` refuses to run unless `EXPECTED_SHA256` matches it, before reading a row.
  `.gitignore` ignores `backend/eval/results/` and `backend/eval/data/test*`.
- **What gets committed:** a metrics-only JSON (`METRICS_OUT`: no message text, no per-row data,
  no critical-miss listing). The full report stays local.

## Consequences

- The numbers in 4B and 4.5 are comparable: the rules can't move after the baseline.
- Free-text locations are measured weakly (text only); see `docs/nlp.md`, "Known limitations".
- A model that refuses fewer messages is rewarded on recall of real requests, but every wrong
  refusal of an emergency shows up as a listed critical miss.

## Alternatives considered

- **Score refused messages as "no prediction" and leave them out of urgency:** hides the worst
  failure (an emergency refused outright) from the critical-miss rate.
- **Geocode free-text gold locations with Nominatim during eval:** not deterministic, sends
  message text to a third party, and Nominatim's answers are not ground truth either.
- **scikit-learn for the metrics:** a large dependency for four short functions that are easier
  to check by hand.
