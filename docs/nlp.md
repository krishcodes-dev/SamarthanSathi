# NLP: how it is measured, and how well it does

The NLP turns a free-text SOS message into a need type, quantity, location and urgency (U1–U5).
It is keyword rules, regex, spaCy NER and spaCy word vectors; nothing is trained. This page records
how it is measured and the numbers. Gameplan Phase 4; ADRs 0005 and 0018.

## Method

`make eval SPLIT=dev FILE=<labelled csv>` runs every message through `analyze_message` (validate,
extract, resolve the location, score urgency), the same pipeline as submit minus corrections and
storage. It runs offline: Nominatim is off (`GEOCODING_EXTERNAL_ENABLED=false`) and nothing
connects to the database, so the same file always gives the same numbers. It prints a Markdown
summary and writes a JSON report with every row's prediction to `backend/eval/results/`
(gitignored: it holds message text). `METRICS_OUT=path` also writes the numbers alone, with no
message text and no rows; that file is what gets committed for the baseline and the final score.
`SPLIT=test` refuses to run unless `EXPECTED_SHA256` is given and matches the file's sha256,
checked before any row is read.

Metrics (`backend/eval/metrics.py`; the scoring rules are ADR 0018):

| Metric | Scored on | Definition |
|---|---|---|
| Need type accuracy | gold requests | predicted need type = gold; no prediction counts as `none` |
| Need type macro-F1 | gold requests | mean of per-class F1 over the need types in the gold labels |
| Need type confusion | gold requests | counts of gold × predicted |
| Non-request precision / recall | all rows | positive class: `is_request = no`; predicted positive: the validator refused the message |
| Location hit | gold requests with a gazetteer place or `none` | same gazetteer name, or predicted coordinates within 1 km of the gold landmark; `none` is hit only if nothing is extracted |
| Location text match | gold requests with a place outside the gazetteer | one text contains the other, ignoring case and spacing |
| Quantity exact | gold requests | predicted quantity = gold (blank = blank) |
| Urgency exact, within ±1 | all rows | a refused message is predicted U5 |
| Urgency confusion | all rows | counts of gold × predicted level |
| **Critical-miss rate** | gold U1/U2 | share predicted U4/U5; every miss is listed with its id and text |

Every metric is also reported per tag (English, Hinglish, typos, multi-need, vague quantity, no
location, negation, non-request, understatement).

## Dataset

Format and labelling rules: [`docs/nlp-labelling.md`](nlp-labelling.md). Checker:
`make eval-check FILE=...`.

- **Dev set** (`backend/eval/data/`): about 100 messages. Drafted candidates
  (`dev_candidates.csv`, `source=claude-draft`) with need type, quantity and location pre-filled
  for review, and messages Krish writes (`source=krish`). Krish labels every urgency. Used to find
  and fix errors.
- **Reporter corrections are not imported** (`source=correction`) until real reporters use the
  app (Phase 8). The corrections stored today come from test runs, not from people in a crisis.
- **Frozen test set:** about 50 messages written by Krish and friends only, kept outside the repo
  until Phase 4.5, its sha256 recorded before scoring. Scored once, at the end.

## Baseline

_To be recorded in Phase 4B, on the labelled dev set, before any fix._

## Fixes

_Phase 4.4: each fix, the dev-set error it addresses, and the change in the numbers._

## Final test-set score

_Phase 4.5: before/after on the frozen test set, with its sha256._

## Known limitations

- **Locations outside the gazetteer are measured by text only.** The eval runs with Nominatim off,
  so a place outside the 50 landmarks never gets coordinates. Whether production Nominatim would
  place it correctly isn't measured. The location text match only says the right words were
  picked out of the message.
- **A gazetteer hit can't tell a near miss inside 1 km** from the exact place, and a wrong
  landmark within 1 km of the right one counts as a hit (for example Andheri Station and Govindi
  Hospital share coordinates).
- **`affected_count` and `other_needs` are labelled but not scored yet.**
- **The labels are one person's judgement**, urgency especially. There is no second labeller to
  measure agreement.
- **The dev candidates were drafted by Claude**, so they may be easier or more uniform than real
  messages. The test set is human-written for this reason.
