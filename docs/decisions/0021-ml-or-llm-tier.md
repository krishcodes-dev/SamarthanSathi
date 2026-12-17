# 0021. Whether to add an ML or LLM tier to the NLP

- **Status:** Accepted (2026-12-09, after the Phase 4 review), to be carried out after v1 is live
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 4.5; D5 (ADR 0005), D8 (ADR 0008), D10 (ADR 0010)

## Context

The NLP is rules: keyword lists, regex, a gazetteer and spaCy NER (ADR 0019). The frozen test set
(50 messages written by Krish, scored once in 4C; `docs/nlp.md`, "Final test-set score") shows
what the rules fixed and what they can't:

| Metric | Dev final | Test baseline | Test final |
|---|---|---|---|
| Critical misses (gold U1/U2 → U4/U5) | 0/50 | 21/33 | 2/33 |
| Emergency recall | 44/50 | 7/33 | 21/33 |
| U1 recall | 29/36 | 4/23 | 8/23 |
| Need type accuracy | 80/90 | 17/39 | 25/39 |
| Non-request recall | 10/10 | 2/11 | 4/11 |
| Urgency exact | 81/100 | 9/50 | 19/50 |

Eight test messages turned out to be copies of dev messages; on the other 42, the final pipeline
scores critical misses 2/30, emergency recall 18/30, U1 recall 6/20 and need type 17/31.

The gap between dev and test is mostly wording, not difficulty: the untuned baseline scores about the
same on both sets, and the tuned rules score far higher on the set they were tuned on. The test
failures are the ones a keyword list can't fix:

- 15 of 23 U1 messages score U2 or U3 because the danger is described, not named with a listed
  word, or misspelt twice. U1 needs a listed life-threatening sign.
- 7 of 11 non-requests (thanks, updates, offers, warnings) stay in the queue, because a message
  with a need or danger word is kept as a request for safety. One scored U1.
- Multi-need messages and medical vs rescue are decided by a fixed order, not by meaning.

Each of these is a reading-comprehension problem, which is what a language model is for. But
there is no evidence yet that one would do better here: nothing has been measured, and the test
set can no longer measure it, because it has been read and is now in the repo.

Measured cost of today's rules (dev set, this machine): 5.2 ms median and 8.7 ms p95 per message,
and 359 MB peak memory for the pipeline with spaCy `en_core_web_md` loaded, before the web server
and database driver. Render Free allows 512 MB (ADR 0008).

## Options and their costs

**A local ML model** (a fine-tuned classifier, or a small transformer for urgency):

- Memory: the rules already use about 359 MB of 512. A small transformer and its runtime add
  hundreds of MB, so it doesn't fit on Render Free without dropping spaCy `md` or paying for a
  bigger instance.
- Data: there are 150 labelled messages, 50 of them now spent. That is not enough to train or to
  validate a classifier for five urgency levels and eight need types.
- Latency: tens of ms on CPU. Explainability: a score with no reason attached.

**A hosted LLM call** (for example Claude Haiku 5.5, the provider's model for classification and
extraction), with the labelling guide as the prompt:

- Money: list prices per million tokens are $0.10 input and $0.50 output for Haiku 5.5, and $2 /
  $10 for Sonnet 5.5 (platform.claude.com, checked 2026-12-09). A prompt of about 1,500 tokens (the
  guide's rubric and the output schema) plus the message, and about 150 output tokens, costs about
  $0.00023 per message on Haiku (about ₹0.02, $0.23 per 1,000 messages) and about $0.0046 on
  Sonnet. Prompt caching cuts the input part further. Cheap at demo volume, but it is the project's
  first running cost, and a public SOS form can be spammed (rate limits are Phase 5.3).
- Latency: a network round trip to the provider, not measured here, against about 5 ms for the
  rules. It can't block submit; it has to run after the request is stored, or have a short timeout.
- Explainability: the rules say which keyword set the level, and the dashboard shows it. An LLM's
  stated reason is not a guaranteed account of why it chose the level, and the same message can
  get different answers.
- Privacy: SOS messages hold names, phone numbers, addresses and medical conditions. Sending them
  to a third party means a provider processes personal and health data, with its own retention
  terms, which have to be checked and stated to reporters (India's DPDP Act, 2023). Phone numbers
  can be masked before sending; the rest of the message can't.
- Availability: an outage or rate limit at the provider must not stop intake. The rules have to
  stay as the result whenever the call fails.
- Memory: an HTTP client only, so it fits in 512 MB.

## Decision

**Timing:** after v1 is live (gameplan D10, ship v1 early; ADR 0010). Until then the NLP rules
stay frozen and nothing below starts.

Do not add either tier to the live pipeline now. Instead:

1. **Write a new held-out set first.** About 50 messages by people who have not seen the rules
   (not Krish, not Claude), labelled by Krish with the guide, sealed by sha256 as in Phase 4.
   Without it no NLP change, rules or model, can be measured honestly again.
2. **Then run one offline experiment:** an LLM as an escalate-only second opinion for urgency.
   The rules run first, as now. The LLM may raise the level (never lower it) and may flag a likely
   non-request for a dispatcher to confirm; it never removes a message from the queue. Score the
   rules alone and rules + LLM on the new set with the existing harness.
3. **Adopt it only if** it raises U1 recall and emergency recall without raising over-triage, with
   the call off by default behind a setting, phone numbers masked, a timeout after which the rules
   stand, and the dashboard showing which tier set the level and why.

A local ML model is not pursued: it doesn't fit the memory budget, and there isn't the data to
train or check it.

## Consequences

- The rules stay frozen (`docs/nlp.md`), and the test numbers stay the honest current figures.
- The next NLP step costs labelling time (a new held-out set) before any code.
- If the experiment is adopted: a first per-message cost, a third-party data processor to disclose,
  and a second source of urgency that the dashboard has to explain. Escalate-only keeps the rules'
  floor: the LLM can only make the queue more cautious.
- If it isn't: the limits in `docs/nlp.md` ("Known limitations") stand, and the README says so.

## Note (2026-12-17): bug fixes in frozen code

A fix to the frozen NLP code doesn't need a new held-out set when all four hold: the code did
something other than what it was written to do; the fix wasn't tuned on any labelled data; no dev
metric drops; and it is recorded in `docs/nlp.md` under "Bug fixes after the freeze". Anything
else, including a new keyword or a changed threshold chosen to improve a score, is a rule change
and still needs the new set. The first such fix was landmark matching (PR #30).

## Alternatives considered

- **Add an LLM tier now, decided by the test numbers:** the test set has been read and is in the
  repo, so a gain on it would not be evidence.
- **LLM replaces the rules:** loses the explainable baseline and the offline fallback, and puts
  every message through a third party.
- **Keep tuning the rules:** each new keyword fits the messages it was written from; the dev-to-test
  gap shows how far that carries.
- **Local transformer:** see "Options"; memory and data rule it out on the current hosting.
