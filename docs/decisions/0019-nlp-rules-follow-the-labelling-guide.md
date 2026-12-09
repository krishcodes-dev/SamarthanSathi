# 0019. NLP rules follow the labelling guide, and keep only what the dev set supports

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** D5, D11, Phase 4.4

## Context

The baseline on the labelled dev set (docs/nlp.md) missed 28 of 50 emergencies, found no
non-request, and got 37 of 90 need types right. Phase 4.4 fixes the rules against the dev
errors. Several fixes are design choices, not bug fixes: they change what the API accepts, what
the scorer means by a level, and which parts of the pipeline exist at all.

## Decision

- **The labelling guide is the spec.** Need type, quantity and location follow its rules: the
  primary need comes from the guide's order, not from keyword counts; quantity counts units of the
  main need, or the head-count for food, water and blankets; for transport the location is the
  pickup point.
- **Non-requests are refused.** A question, weather chat, thanks or an offer of help, with no
  request verb and no danger sign, is a validator error (400). Called directly, extraction flags it
  `not_a_request` and urgency scores it U5.
- **A request is at least U3** (the guide's "real hardship, help today"). It is U4 only when the
  sender says it can wait and nothing in it is serious.
- **The spaCy word-vector fallback for need type is removed.** Once it only ran when no keyword
  matched, it scored no better than the guide's `other`.
- **Urgency keeps a component only if removing it makes the dev scores worse** (ablation in
  docs/nlp.md). Emotional, time and vulnerable keywords, the affected-count multiplier, one
  understatement bonus and confidence scaling of the need-type points are gone. Every constant
  left is named, with a reason.
- **Matching is shared** (`app/utils/text.py`): whole words, a negation window (English before,
  Hindi after), resolved and forecast cues, and one dropped letter in words of six or more letters.

## Consequences

- Dev scores are much higher (docs/nlp.md), but they are tuned on the dev set. 80 of its 100
  messages were drafted by Claude, so the real measure is the human-written test set in Phase 4.5.
- Clients now get a 400 for chat that used to be stored as a low-urgency request.
- Five old expectations in `tests/test_urgency.py` disagree with the dev labels. They stay as
  strict xfails, unchanged, until Krish decides which is right.
- A smaller scorer is easier to explain to a dispatcher, but its levels now lean on the
  life-threatening list and the floor. A sign missing from that list shows up as U3, not U1.

## Alternatives considered

- **Keep the semantic fallback:** same accuracy, one more moving part, and its wrong answers are
  harder to explain than `other`.
- **Score non-requests U5 but accept them:** they would fill the dispatch queue with items nobody
  can act on.
- **Tune the urgency weights for the best dev score:** overfits 100 messages. Removing what
  doesn't help is more robust than tuning what is left.
