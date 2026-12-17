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
| Non-request precision / recall | all rows | positive class: `is_request = no`; predicted positive: the validator refused the message, or it was stored with the `not_a_request` flag (4B review) |
| Location hit | gold requests with a gazetteer place or `none` | same gazetteer name, or predicted coordinates within 1 km of the gold landmark; `none` is hit only if nothing is extracted |
| Location text match | gold requests with a place outside the gazetteer | one text contains the other, ignoring case and spacing |
| Quantity exact | gold requests | predicted quantity = gold (blank = blank) |
| Urgency exact, within ±1 | all rows | a refused message is predicted U5 |
| Urgency confusion | all rows | counts of gold × predicted level |
| **Critical-miss rate** | gold U1/U2 | share predicted U4/U5; every miss is listed with its id and text |
| Emergency recall (ADR 0020) | gold U1/U2 | share predicted U1/U2 |
| U1 recall (ADR 0020) | gold U1 | share predicted U1 |
| Over-triage (ADR 0020) | gold U3–U5 | share predicted U1 (lower is better) |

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
- **Test set** (`backend/eval/data/test.csv`, sha256 `39794bbe…a582`, the value sealed in
  `docs/gameplan.md`): 50 messages written and labelled by Krish (`source=krish`), kept outside
  the repo until it was scored once, in session 4C, on the baseline commit (tag `nlp-baseline`)
  and on the final commit. Committed afterwards, byte for byte. 39 requests and 11 non-requests;
  urgency U1 23, U2 10, U3 9, U4 4, U5 4. Tags: English 35, Hinglish 15, typos 5 (the other
  slices, such as understatement and multi-need, are described in its notes but not tagged).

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
| Emergency recall (gold U1/U2 → U1/U2) | 22% (11/50) |
| U1 recall (gold U1 → U1) | 25% (9/36) |
| Over-triage (gold U3–U5 → U1) | 10% (5/50) |

Worst slices: understatement (critical misses 9/9, need type 0/9), Hinglish (critical misses
12/16, need type 7/29), typos (need type 2/9, location 0/4).

The largest error groups: urgency scored too low for routine needs (32 of 39 gold U3 scored U4 or
U5) and for emergencies described without an English danger keyword (the 28 critical misses);
no need type found (22 requests); "water" or "pani" describing a flood read as a water request
(19); no quantity found (26 requests; unit nouns such as tankers, boats and tempos, "a"/"an", and
the per-person head-count rule); no non-request detected (0/10); place names lost after Hinglish
postpositions or in lower case, and fuzzy matches to the wrong landmark.

## Fixes

Phase 4.4 (session 4B). One commit per fix, each with unit tests on sentences that are not in the
dev set; the dev eval was re-run after each one. A fix was kept only if it helped without raising
the critical-miss rate. No rule names a dev message, and every keyword or pattern has a one-line
reason in the code. Final metrics-only JSON: `backend/eval/metrics/dev-final.json`.

| Step | Need acc | Need F1 | Non-req P / R | Location hit | Location text | Quantity | Urgency exact | ±1 | Critical misses |
|---|---|---|---|---|---|---|---|---|---|
| Baseline (unchanged pipeline) | 37/90 | 0.42 | 0/1 / 0/10 | 44/55 | 10/35 | 62/90 | 20/100 | 38/100 | 28/50 |
| 1. Urgency keywords: whole words, negation and past/forecast cues, more life-threatening signs (English, Hindi, Hinglish) | 37/90 | 0.42 | 0/1 / 0/10 | 44/55 | 10/35 | 62/90 | 35/100 | 61/100 | 8/50 |
| 2. Non-requests detected, scored U5 (refused at the time; stored and flagged after the 4B review) | 37/90 | 0.42 | 10/10 / 10/10 | 44/55 | 10/35 | 62/90 | 38/100 | 63/100 | 8/50 |
| 3. Every request at least U3; at most U4 when the sender says it can wait | 37/90 | 0.42 | 10/10 / 10/10 | 44/55 | 10/35 | 62/90 | 71/100 | 89/100 | 0/50 |
| 4. Need type by the guide: whole words, negation-aware signs, place names and flood water masked, guide order, `other`; semantic fallback dropped | 78/90 | 0.87 | 10/10 / 10/10 | 44/55 | 10/35 | 62/90 | 73/100 | 90/100 | 0/50 |
| 5. One dropped letter tolerated in 6+ letter keywords | 79/90 | 0.86 | 10/10 / 10/10 | 44/55 | 10/35 | 62/90 | 77/100 | 94/100 | 0/50 |
| 6. Location: gazetteer first, Hinglish postpositions, sign-offs, stricter fuzzy match | 79/90 | 0.86 | 10/10 / 10/10 | 55/55 | 31/35 | 62/90 | 77/100 | 94/100 | 0/50 |
| 7. Quantity: units of the main need, "a" = 1, per-person head-count | 79/90 | 0.86 | 10/10 / 10/10 | 55/55 | 31/35 | 86/90 | 77/100 | 94/100 | 0/50 |
| 8. "chawl" is not a typo of "chawal" | 80/90 | 0.89 | 10/10 / 10/10 | 55/55 | 31/35 | 86/90 | 77/100 | 94/100 | 0/50 |
| 9. Transport: the pickup point is the location | 80/90 | 0.89 | 10/10 / 10/10 | 55/55 | 32/35 | 86/90 | 77/100 | 94/100 | 0/50 |
| 10. Urgency simplified after ablation | 80/90 | 0.89 | 10/10 / 10/10 | 55/55 | 32/35 | 86/90 | 81/100 | 96/100 | 0/50 |
| 11. 4B review: non-requests stored and flagged; never one if it names a need or danger sign | 80/90 | 0.89 | 7/7 / 7/10 | 55/55 | 32/35 | 86/90 | 78/100 | 93/100 | 0/50 |
| 12. 4B review: only an undenied danger sign overrides the shape; a need keyword needs a request verb | 80/90 | 0.89 | 10/10 / 10/10 | 55/55 | 32/35 | 86/90 | 81/100 | 96/100 | 0/50 |

What each fix answers:

1. **Urgency keywords** (`app/utils/text.py`, `urgency.py`). Every keyword list now matches whole
   words only ("icu" no longer matches inside "difficult"). A danger the message denies ("nobody is
   bleeding", "khoon nahi beh raha") or calls over or only forecast ("the fire is out", "flood
   warning") scores nothing. The life-threatening list now covers unresponsiveness, breathing,
   stroke and heart signs, live wires and fumes, rising water, and their Hindi and Hinglish
   forms. Critical misses: 28 → 8.
2. **Non-requests** (`app/services/intent.py`). A question, weather chat, thanks or an offer of
   help, with no request verb and no danger sign, is flagged `not_a_request` and scores U5. After
   the 4B review it is stored, not refused (docs/api.md), and a safety rule applies: an undenied
   danger sign always makes a message a request, whatever its shape; a need keyword does so in an
   information question, thanks or offer only with a request verb (row 12). A first version that
   counted any need keyword stored 3 dev non-requests as U3 requests (row 11).
3. **Request floor.** The guide's U3 is "real hardship, help today", and the dev labels put every
   request that doesn't say it can wait at U3 or above. A request now scores at least U3 and
   drops to U4 only when the sender says it can wait ("not urgent", "by tomorrow") and nothing in
   it is serious. Critical misses: 8 → 0.
4. **Need type.** Resources ("food", "tanker") are never negated; signs ("injured", "trapped")
   are. Place names ("Sion Hospital"), flood descriptions ("water rising", "pani bhar gaya"),
   declined resources ("no ambulance needed") and an existing shelter ("at the shelter") are
   masked first. With several needs the primary follows the guide's order (rescue › medical ›
   water › food › shelter › blankets › transport › other), not keyword counts. A request that
   names no need is `other`. The spaCy word-vector fallback was removed: once it only ran when no
   keyword matched, it scored no better than `other` (77/90 either way) and was wrong on more
   rows.
5. **Typos.** A word that is a 6+ letter keyword with one letter dropped counts ("trappd",
   "bleding", "colapsed"). Shorter words make real words ("tents" → "tens").
6. **Location.** A gazetteer name anywhere in the message, in any case and with "stn" read as
   "station", comes first. Otherwise the place is read before a Hinglish postposition ("Sakinaka
   mein", "kalina se"), after an English preposition, or from a sign-off at the end, and
   candidates that are verbs, need words or household words ("bhejo", "chest", "building") are
   dropped. Fuzzy matches below 0.8 are rejected (at 0.5 "Wadala" matched "Dadar East").
7. **Quantity**, by the guide: the main need's units ("4 water tankers"), a bare singular unit as
   one ("tanker bhejo"), and for food, water and blankets the head-count when no units are given.
8. **"chawl"** (a Mumbai tenement) was read as "chawal" (rice) by fix 5.
9. **Transport pickup**: the guide's location for transport is where people are picked up.
10. **Urgency simplified**, from the ablation below.

### Urgency ablation

Each component switched off alone, on the dev set, after fixes 1–9.

| Component removed | Urgency exact | Within ±1 | Critical misses | Kept? |
|---|---|---|---|---|
| (none) | 77/100 | 94/100 | 0/50 | |
| Life-threatening keywords | 53/100 | 80/100 | 0/50 | yes |
| High-urgency keywords | 77/100 | 93/100 | 0/50 | yes (±1) |
| Time-sensitive keywords | 76/100 | 94/100 | 0/50 | see round 2 |
| Vulnerable-people keywords | 76/100 | 93/100 | 0/50 | see round 2 |
| Emotional keywords | **78/100** | 94/100 | 0/50 | no: removed |
| Need-type base | 75/100 | 90/100 | 0/50 | yes |
| Need-type base without confidence scaling | **81/100** | **96/100** | 0/50 | scaling removed |
| Affected-count multiplier | 77/100 | 94/100 | 0/50 | no change: removed |
| Understatement: short medical/rescue message | 75/100 | 93/100 | 0/50 | yes |
| Understatement: counts without a plea | 77/100 | 94/100 | 0/50 | no change: removed |
| Understatement: calm medical/rescue report with a place | 76/100 | 94/100 | 0/50 | yes |
| Request floor (U3) | 44/100 | 68/100 | 5/50 | yes |
| Can-wait cap (U4) | 76/100 | 94/100 | 0/50 | yes |

Round 2, on the scorer without the removed parts: time-sensitive and vulnerable keywords no longer
changed any level (81/100 and 96/100 with or without them), so they were removed too. Round 3, the
final scorer:

| Component removed | Urgency exact | Within ±1 | Critical misses |
|---|---|---|---|
| (none) | 81/100 | 96/100 | 0/50 |
| - life-threatening | 59/100 | 91/100 | 0/50 |
| - high-urgency | 80/100 | 94/100 | 0/50 |
| - need-type base | 76/100 | 91/100 | 0/50 |
| - short critical bonus | 76/100 | 93/100 | 0/50 |
| - calm report bonus | 77/100 | 94/100 | 0/50 |
| - both bonuses | 76/100 | 93/100 | 0/50 |
| - request floor | 49/100 | 77/100 | 5/50 |
| - can-wait cap | 80/100 | 96/100 | 0/50 |

Every component left helps. The constants that remain are named in `urgency.py` with a reason.

### What is still wrong on dev

- **No critical misses.** Six emergencies are still one level low: two U1 scored U3 ("water is at
  our waist… my old father cannot walk", "my dad isnt wakng up": the second has a two-letter
  typo), four U2 scored U3.
- Need type: 10/90 wrong. Typos the one-letter rule can't reach ("fod", "watr", "docter"), "a man
  collapsed" read as rescue rather than medical, "stuck in the camp" read as rescue, and words
  that are not the request ("boats were damaged").
- Over-triage: "flood" alone is a life-threatening sign, so "flood water entered our chawl… need a
  place to stay" scores U1 (gold U3).

### Emergency recall, U1 recall and over-triage (ADR 0020)

The baseline was rescored from the `nlp-baseline` commit in a git worktree (same pipeline, current
eval harness); both metrics JSONs carry these fields.

| Metric | Dev baseline | Dev final |
|---|---|---|
| Emergency recall (gold U1/U2 → U1/U2) | 11/50 | 44/50 |
| U1 recall (gold U1 → U1) | 9/36 | 29/36 |
| Over-triage (gold U3–U5 → U1, lower is better) | 5/50 | 2/50 |

Per tag (baseline → final):

| Tag | Emergency recall | U1 recall | Over-triage |
|---|---|---|---|
| english | 8/34 → 28/34 | 8/25 → 19/25 | 4/34 → 1/34 |
| hinglish | 3/16 → 16/16 | 1/11 → 10/11 | 1/16 → 1/16 |
| typos | 0/4 → 3/4 | 0/4 → 3/4 | 0/5 → 0/5 |
| multi-need | 3/5 → 5/5 | 1/3 → 3/3 | 0/6 → 0/6 |
| vague-quantity | 3/12 → 11/12 | 2/8 → 6/8 | 1/9 → 0/9 |
| no-location | 0/5 → 4/5 | 0/3 → 3/3 | 0/8 → 0/8 |
| negation | 0/3 → 2/3 | 0/1 → 1/1 | 2/7 → 0/7 |
| non-request | n/a | n/a | 1/10 → 0/10 |
| understatement | 0/9 → 6/9 | 0/7 → 5/7 | n/a |

## Guide clarifications after 4C

Label questions raised in 4B. The dev labels and the labelling guide are unchanged; every score
above uses Krish's values. To settle after the test-set scoring in 4C:

| id | field | current value | question |
|---|---|---|---|
| dev-099 | is_request | no | "Is anyone available to donate clothes?…": an offer, or a request for clothes (blankets)? |
| dev-098 | tags | includes `vague-quantity` | The message has no vague amount. Should the tag go? |
| dev-088 | affected_count | 3 | "meri wife aur do bacche": does the sender count as a fourth person? |
| dev-095 | other_needs, tags | empty, `multi-need` | Pads and soap are both `other`: is it multi-need, and if so what goes in other_needs? |
| dev-082 | quantity | blank | "send rescue team": is a team a unit (quantity 1)? The guide's unit list doesn't say. |
| dev-007 | urgency | U3 | Flood water inside a chawl, 15 families need a place to stay: the pipeline says U1 ("flood" is a life-threatening sign). Is a flood inside homes U1? |

## Final test-set score

Phase 4.5, session 4C. The test file's sha256 was checked against the value sealed in
`docs/gameplan.md` (`39794bbe0a1231f464045906c12c9b68e0336adcd86770eabae58ca06644a582`) before
any row was read, and `make eval SPLIT=test` checked it again. Each pipeline was scored once:

- **Test baseline:** the `nlp-baseline` commit's `backend/app`, run from a temporary git worktree
  with the current eval harness, as the dev baseline was rescored. The harness imports a flag name
  from `app/services/intent.py`, which the baseline doesn't have, so the worktree copy defined the
  same string itself; the baseline never emits that flag. That worktree reproduced the committed
  `dev-baseline.json` exactly before the test set was scored.
- **Test final:** main at `6c9ad89`.

Metrics-only JSONs: `backend/eval/metrics/test-baseline.json` and `test-final.json` (every
metric of ADR 0018 and ADR 0020, overall and per tag, on all 50 messages; `file` is the name the
set had when scored).

**Headline: the 42 held-out messages.** test-001 to test-008 turned out to be exact copies of
dev-001 to dev-008 (see below), so the honest numbers for unseen messages leave them out. These
come from the same two runs with those 8 rows dropped; nothing was scored again.

| Metric | Dev baseline | Dev final | Held-out baseline (42) | Held-out final (42) |
|---|---|---|---|---|
| Need type accuracy (requests) | 37/90 (41%) | 80/90 (89%) | 10/31 (32%) | 17/31 (55%) |
| Need type macro-F1 (requests) | 0.42 | 0.89 | 0.27 | 0.47 |
| Non-request precision | 0/1 (0%) | 10/10 (100%) | 2/2 (100%) | 4/5 (80%) |
| Non-request recall | 0/10 (0%) | 10/10 (100%) | 2/11 (18%) | 4/11 (36%) |
| Location hit (gazetteer or none) | 44/55 (80%) | 55/55 (100%) | 5/10 (50%) | 6/10 (60%) |
| Location text match (outside the gazetteer) | 10/35 (29%) | 32/35 (91%) | 3/21 (14%) | 12/21 (57%) |
| Quantity exact (requests) | 62/90 (69%) | 86/90 (96%) | 26/31 (84%) | 27/31 (87%) |
| Urgency exact | 20/100 (20%) | 81/100 (81%) | 7/42 (17%) | 13/42 (31%) |
| Urgency within ±1 level | 38/100 (38%) | 96/100 (96%) | 16/42 (38%) | 31/42 (74%) |
| **Critical misses** (gold U1/U2 → U4/U5) | **28/50 (56%)** | **0/50 (0%)** | **21/30 (70%)** | **2/30 (7%)** |
| Emergency recall (gold U1/U2 → U1/U2) | 11/50 (22%) | 44/50 (88%) | 5/30 (17%) | 18/30 (60%) |
| U1 recall (gold U1 → U1) | 9/36 (25%) | 29/36 (81%) | 2/20 (10%) | 6/20 (30%) |
| Over-triage (gold U3–U5 → U1, lower is better) | 5/50 (10%) | 2/50 (4%) | 1/12 (8%) | 1/12 (8%) |

The two critical misses left (test-032, test-041) are both scored U5 by the non-request rule.

### All 50 messages, as scored

test-001 to test-008 are exact copies of dev-001 to dev-008 (same text and labels; the rules were
tuned on them, and the final pipeline gets all 8 need types and 6/8 urgencies right), so this
table flatters the final pipeline slightly.

| Metric | Dev baseline | Dev final | Test baseline | Test final |
|---|---|---|---|---|
| Need type accuracy (requests) | 37/90 (41%) | 80/90 (89%) | 17/39 (44%) | 25/39 (64%) |
| Need type macro-F1 (requests) | 0.42 | 0.89 | 0.44 | 0.65 |
| Non-request precision | 0/1 (0%) | 10/10 (100%) | 2/2 (100%) | 4/5 (80%) |
| Non-request recall | 0/10 (0%) | 10/10 (100%) | 2/11 (18%) | 4/11 (36%) |
| Location hit (gazetteer or none) | 44/55 (80%) | 55/55 (100%) | 12/17 (71%) | 13/17 (76%) |
| Location text match (outside the gazetteer) | 10/35 (29%) | 32/35 (91%) | 4/22 (18%) | 13/22 (59%) |
| Quantity exact (requests) | 62/90 (69%) | 86/90 (96%) | 32/39 (82%) | 35/39 (90%) |
| Urgency exact | 20/100 (20%) | 81/100 (81%) | 9/50 (18%) | 19/50 (38%) |
| Urgency within ±1 level | 38/100 (38%) | 96/100 (96%) | 20/50 (40%) | 38/50 (76%) |
| **Critical misses** (gold U1/U2 → U4/U5) | **28/50 (56%)** | **0/50 (0%)** | **21/33 (64%)** | **2/33 (6%)** |
| Emergency recall (gold U1/U2 → U1/U2) | 11/50 (22%) | 44/50 (88%) | 7/33 (21%) | 21/33 (64%) |
| U1 recall (gold U1 → U1) | 9/36 (25%) | 29/36 (81%) | 4/23 (17%) | 8/23 (35%) |
| Over-triage (gold U3–U5 → U1, lower is better) | 5/50 (10%) | 2/50 (4%) | 2/17 (12%) | 2/17 (12%) |

Per tag, all 50 (baseline → final):

| Tag | n | Need acc | Urgency exact | ±1 | Critical misses | Emergency recall | U1 recall |
|---|---|---|---|---|---|---|---|
| english | 35 | 13/28 → 19/28 | 7/35 → 13/35 | 16/35 → 28/35 | 11/22 → 0/22 | 6/22 → 15/22 | 3/15 → 3/15 |
| hinglish | 15 | 4/11 → 6/11 | 2/15 → 6/15 | 4/15 → 10/15 | 10/11 → 2/11 | 1/11 → 6/11 | 1/8 → 5/8 |
| typos | 5 | 2/5 → 4/5 | 0/5 → 1/5 | 1/5 → 5/5 | 2/5 → 0/5 | 1/5 → 5/5 | 0/4 → 0/4 |

### The dev-to-test gap

On the 42 held-out messages the fixes are real: critical misses fell from 21/30 to 2/30, emergency
recall rose from 5/30 to 18/30, and every metric improved except non-request precision (2/2 → 4/5)
and over-triage (1/12 both times). But the final pipeline is much worse there than on dev: need
type 89% → 55%, urgency exact 81% → 31%, U1 recall 81% → 30%, non-request recall 100% → 36%. The
reasons, most important first:

1. **The rules were tuned on dev.** Every keyword, phrase and cue added in 4.4 came from reading
   dev errors. The test set says the same things in other words, and a keyword list only knows the
   words it was given. The baselines show this is overfitting, not a harder test set: the untuned
   pipeline scores about the same on both (need type 41% vs 44%, critical misses 56% vs 64%,
   urgency exact 20% vs 18%; on the 42 messages not copied from dev the test set is somewhat
   harder: 32%, 70%, 17%). The tuned pipeline opens a far wider gap than that.
2. **80 of the 100 dev messages were Claude drafts**; the test set was written by the author.
   Drafted messages are more uniform: one need, one danger word, a clean place name. The test
   messages are more like real ones: forwards, two-error typos, dangers described rather than
   named, several needs at once, understatement phrased in new ways, and news, warnings and
   thanks that mention dangers without asking for anything.
3. **Labelling differences outside the NLP.** The guide says a non-request is always U5; 7 of the
   11 test non-requests are labelled U1–U4 (test-034, 037, 038, 041, 042, 045, 049), so the
   pipeline can't score them exactly even when it gets them right, and two of them (test-041 U2,
   test-049 U2) count in the critical-miss and emergency denominators. On the 39 requests alone,
   the final pipeline scores urgency exact 18/39, within ±1 32/39, critical misses 1/30 and
   emergency recall 21/30. The headline numbers above are as scored, with the labels as written.
4. **Eight test messages are dev messages** (see "All 50 messages, as scored"), which is why the
   headline uses the other 42.
5. **Small numbers.** One test row is 2 points overall, 3 points of emergency recall and 4 of U1
   recall. The direction of every change is clear; the exact percentages are not precise.

Where the final pipeline fails on test (ids only; the set is in the repo):

- **U1 scored U2 (9 rows: test-001, 009, 011, 015, 016, 019, 022, 023, 026).** U1 needs a
  life-threatening keyword; without one, need-type and high-urgency points stop at U2. These
  dangers are worded in ways the list doesn't hold, or with more than one typo.
- **Emergencies scored U3 (10 rows: test-012, 020, 031, 033, 034, 048 gold U1; test-025, 036,
  043, 049 gold U2).** No danger sign and no serious need found, so the request floor (U3) is all
  they get. Several are vulnerable people (infants, seniors, someone on a home medical device);
  the vulnerable-people keywords were removed in 4.4 because they changed no dev level.
- **Non-requests read as requests (7 of 11).** Thanks, relief updates, offers, warnings, rumour
  corrections and complaints that mention a need or a danger are kept as requests by the 4B safety
  rule; a thank-you that mentions a rescue scored U1 (test-040). The reverse also happens once: a
  real need phrased as a question was flagged as a non-request and scored U5 (test-032).
- **Need type (14 of 39 wrong).** Multi-need messages where the author's primary differs from the
  guide's order (test-027, 029, 039, 048), medical vs rescue (test-018, 019, 021, 024), needs no
  keyword covers (test-012, 020, 035, 036), flood water read as a water request (test-033), and
  the question flagged as a non-request (test-032).
- **Location (9 of 22 text matches wrong).** Hinglish time words and common nouns taken as
  the place, and multi-word places before a Hinglish postposition not found at all.

**The NLP rules are now frozen against this test set.** No change was made to `backend/app` in
4C, and none will be made on the strength of these results: any later change to the rules makes
these test numbers stale, and the test set can no longer measure it honestly. A future change
needs a new held-out set (see Known limitations).

## Bug fixes after the freeze

These change no rule's intent and were not tuned on any data. Each one fixes code that did
something other than what it was written to do. The test set was not scored again.

**Landmark matching (`backend/app/services/location.py`).** There were three faults:

- `normalize_location` removed "at", "in", "side" and "area" as substrings, so "andheri station"
  became "andheri stion" and "Gateway of India" became "gateway of dia". It now removes whole
  words only.
- An exact landmark name still went through fuzzy scoring, and the penalty for close neighbours
  applied to it. 9 of the 50 landmarks resolved to themselves at 0.85 or less (Andheri Station
  0.79, the six Andheri, Bandra and Dadar East/West entries 0.85, Santacruz Station 0.80), or not
  at all (Gateway of India). At 0.85 or less, production asks Nominatim instead. An exact name
  (after normalizing) now returns that landmark at 1.0 before any fuzzy matching.
- Fuzzy matching scored whole names, so shared words like "station" carried the score: with only
  the two fixes above, "Govandi station" matched Andheri Station. A candidate's distinctive words
  (the name without station, hospital, east, west, temple, lake or beach) must now match the
  input's at the same 0.8 threshold. The whole name still ranks the candidates. "ghatkoper
  station" still matches Ghatkopar Station, now at 0.94 instead of 0.80. "stn", "hosp" and
  one-letter misspellings of station and hospital count as those words, so "andheri staion",
  "kurla staton" and "KEM hosp" still match, as they did before.

**Gazetteer data.** "Govindi Hospital" is gone: it sat on Andheri Station's exact coordinates, and
no such hospital was found, so "Govandi hospital" resolved to it. No label used it. Cooper Hospital
moved from Bandra to its real place in Vile Parle West (19.1078, 72.8362), 5.7 km north, where
`seed_resources.py` already had it. The other 48 entries were checked once against OpenStreetMap
(PR #30 lists the ones more than 1 km off). Four single places among them have moved to OSM's
point: Nair Hospital (18.9730, 72.8219; was 2.0 km off), Goregaon Station (19.1650, 72.8511; 1.2
km), Rajawadi Hospital (19.0788, 72.9014; 1.1 km, and it no longer shares Ghatkopar Station's
coordinates) and Sion Hospital (19.0348, 72.8582; 1.0 km). Andheri East, Andheri West, Santacruz
East, Colaba and Versova were also more than 1 km off but stay: they are areas, not single points.
Dev eval before and after the four moves: every metric is identical; 5 rows' predicted coordinates
moved with their landmark, and each still names the same place.

Tests: `backend/tests/test_location.py` (all 49 landmarks resolve to themselves above 0.85, 18
real stations outside the gazetteer match nothing, also written "stn", typos of the place or of
the generic word still match, "Govandi hospital" matches nothing).

Dev eval before and after: every metric is identical, and so is every one of the 100 per-row
predictions. The eval runs with Nominatim off, so the geocoder falls back to the low-confidence
local match, which already had the right name. The fix shows up in production, where those
landmarks no longer go to Nominatim, and on unlisted places that no longer snap to a wrong
landmark. Neither the dev nor the test set has a message that hits either case.

## Known limitations

- **Locations outside the gazetteer are measured by text only.** The eval runs with Nominatim off,
  so a place outside the 49 landmarks never gets coordinates. Whether production Nominatim would
  place it correctly isn't measured. The location text match only says the right words were
  picked out of the message.
- **A gazetteer hit can't tell a near miss inside 1 km** from the exact place, and a wrong
  landmark within 1 km of the right one counts as a hit (for example Mumbai Central and Nair
  Hospital are 0.5 km apart).
- **`affected_count` and `other_needs` are labelled but not scored yet.**
- **The labels are one person's judgement**, urgency especially. There is no second labeller to
  measure agreement.
- **80 of the 100 dev messages were drafted by Claude** (Krish wrote the other 20, with help from
  Gemini). Drafted messages are likely easier and more uniform than real ones, and every fix was
  tuned on them, so the dev scores above are higher than real-world ones. The human-written test
  set is the honest number, and it is much lower (see "The dev-to-test gap").
- **Urgency is a keyword list with a floor.** U1 needs a listed life-threatening sign. A danger
  described in other words, or misspelt twice, reaches U2 at most, and a serious need with no
  listed sign gets the U3 floor. On the 42 held-out messages, 14 of 20 U1 messages scored U2 or
  U3.
- **Non-request detection is weak on real messages** (4/11 on test). The safety rule that keeps
  any message with a need or danger word as a request protects emergencies, but it also keeps
  thanks, updates, offers and warnings in the queue, and one of them scored U1.
- **Only the main need is extracted.** A message asking for several things gets one need type,
  chosen by a fixed order that doesn't always match what the sender most needs.
- **42 unseen test messages from one author** (8 of the 50 are dev copies). One row moves overall
  rates by about 2 points and U1 recall by 5. There is no Hinglish typo slice and no second writer.
- **Some test labels differ from the labelling guide, and stay as scored.** The guide says a
  non-request is always U5, but 7 of the 11 test non-requests are labelled U1–U4 (test-034 U1;
  test-041 and test-049 U2; test-037, 038, 042 and 045 U4). The pipeline can't score those
  exactly even when it spots the non-request, and test-041 and test-049 sit in the critical-miss
  and emergency denominators (test-041 is one of the two critical misses). Two multi-need
  primaries also differ from the guide's fixed order: test-029 and test-039 are labelled food,
  where the guide puts water first. The sealed labels can't change after scoring, so every number
  above uses them as written; the guide stands.
- **The rules are frozen against the test set.** It is committed (`backend/eval/data/test.csv`)
  and has now been read, so it can't measure a later rule change. Any further NLP work needs a new
  held-out set written by someone who hasn't seen the rules, sealed the same way. An ML or LLM tier
  is deferred until after v1 is live (ADR 0021).
