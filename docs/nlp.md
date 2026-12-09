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

What each fix answers:

1. **Urgency keywords** (`app/utils/text.py`, `urgency.py`). Every keyword list now matches whole
   words only ("icu" no longer matches inside "difficult"). A danger the message denies ("nobody is
   bleeding", "khoon nahi beh raha") or calls over or only forecast ("the fire is out", "flood
   warning") scores nothing. The life-threatening list now covers unresponsiveness, breathing,
   stroke and heart signs, live wires and fumes, rising water, and their Hindi and Hinglish
   forms. Critical misses: 28 → 8.
2. **Non-requests** (`app/services/intent.py`). A question, weather chat, thanks or an offer of
   help, with no request verb and no danger sign, is flagged `not_a_request` and scores U5. After
   the 4B review it is stored, not refused (docs/api.md), and a safety rule applies: a message
   naming any need keyword or danger sign is never a non-request, whatever its shape. That rule
   costs 3 dev non-requests (thanks for food, an offer of food packets, a question about donating
   clothes), which are now stored as U3 requests.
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
- Non-requests that name a need ("Thank you to the team who brought food…", an offer of food
  packets, a question about donating clothes) are stored as U3 requests: the safety rule from the
  4B review puts any need keyword ahead of the message's shape. Non-request recall 7/10.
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
- **80 of the 100 dev messages were drafted by Claude** (Krish wrote the other 20, with help from
  Gemini). Drafted messages are likely easier and more uniform than real ones, and every fix was
  tuned on them, so the dev scores above are probably higher than real-world ones. The
  human-written test set (Phase 4.5) is the honest number.
