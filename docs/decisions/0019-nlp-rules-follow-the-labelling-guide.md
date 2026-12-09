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
- **Non-requests are stored, flagged and scored last.** A question, weather chat, thanks or an
  offer of help, with no request verb, is stored with the flag `not_a_request`, no need type and
  urgency U5, so it sorts last and the dashboard labels it "not a request". Spam keeps its 400.
  Safety rule: an undenied danger sign always makes a message a request, whatever its shape, so an
  emergency asked as a question is always scored. A need keyword makes an information question,
  thanks or offer a request only with a request verb ("send", "need", "chahiye", "bhejo"). In thanks,
  "help" is a noun. (Revised in the 4B review: the first version refused non-requests with a 400; a
  second counted any need keyword as a request, which stored thanks and offers as U3.)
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
- Nothing a sender writes is lost: a misclassified emergency still reaches the queue, and the
  safety rule keeps danger signs out of the non-request class.
- Five old expectations in `tests/test_urgency.py` disagreed with the dev labels; Krish approved
  the labelling guide's values in the 4B review.
- A smaller scorer is easier to explain to a dispatcher, but its levels now lean on the
  life-threatening list and the floor. A sign missing from that list shows up as U3, not U1.

## Alternatives considered

- **Keep the semantic fallback:** same accuracy, one more moving part, and its wrong answers are
  harder to explain than `other`.
- **Refuse non-requests with a 400** (the first version): a wrongly classed emergency would be
  lost, and the sender gets an error instead of help.
- **Tune the urgency weights for the best dev score:** overfits 100 messages. Removing what
  doesn't help is more robust than tuning what is left.
