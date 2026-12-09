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

- **Dev set** (`backend/eval/data/dev.csv`, sha256 `baa7b650…1378`): 100 messages. 80 were
  drafted by Claude (`source=claude-draft`) with need type, quantity and location pre-filled, then
  reviewed; 20 were written by Krish with help from Gemini (`source=krish`). **Every urgency was
  labelled by Krish.** 90 requests and 10 non-requests; urgency U1 36, U2 14, U3 39, U4 1, U5 10.
  Tags: English 68, Hinglish 32, vague quantity 21, no location 13, multi-need 11, negation 10,
  non-request 10, understatement 9, typos 9. Used to find and fix errors; Claude Code never
  edits a label.
- **Reporter corrections are not imported** (`source=correction`) until real reporters use the
  app (Phase 8). The corrections stored today come from test runs, not from people in a crisis.
- **Frozen test set:** 50 messages written and labelled by Krish, kept outside the repo, its
  sha256 recorded in `docs/gameplan.md` (v1.7). Scored once, in session 4C, on the baseline
  commit (tag `nlp-baseline`) and on the final commit.

## Baseline

The unchanged pipeline on the dev set (commit tagged `nlp-baseline`; metrics-only JSON:
`backend/eval/metrics/dev-baseline.json`).

| Metric | Dev baseline |
|---|---|
| Need type accuracy (requests) | 41% (37/90) |
| Need type macro-F1 (requests) | 0.42 |
| Non-request precision | 0% (0/1) |
| Non-request recall | 0% (0/10) |
| Location hit (gazetteer or none) | 80% (44/55) |
| Location text match (outside the gazetteer) | 29% (10/35) |
| Quantity exact (requests) | 69% (62/90) |
| Urgency exact | 20% (20/100) |
| Urgency within ±1 level | 38% (38/100) |
| **Critical-miss rate** (gold U1/U2 → U4/U5) | **56% (28/50)** |

Worst slices: understatement (critical misses 9/9, need type 0/9), Hinglish (critical misses
12/16, need type 7/29), typos (need type 2/9, location 0/4).

The largest error groups: urgency scored too low for routine needs (32 of 39 gold U3 scored U4 or
U5) and for emergencies described without an English danger keyword (the 28 critical misses);
no need type found (22 requests); "water" or "pani" describing a flood read as a water request
(19); no quantity found (26 requests; unit nouns such as tankers, boats and tempos, "a"/"an", and
the per-person head-count rule); no non-request detected (0/10); place names lost after Hinglish
postpositions or in lower case, and fuzzy matches to the wrong landmark.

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
