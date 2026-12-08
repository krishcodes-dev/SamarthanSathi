# 0017. Reporter corrections are applied on submit and stored as labelled data

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** Phase 3.7, Phase 4 (labelled data)

## Context

The confirmation dialog shows the reporter what the pipeline understood (need type, location,
urgency) and lets them correct the need type and the location. Before this change the corrections
went nowhere useful: the frontend submitted the original text with `confirmed: false` and a
`preview_id`, which the backend ignored, then posted the corrections as a JSON string in
`feedback_user.corrected_text`. The stored request, and therefore matching, still used the values
the reporter had just said were wrong. Phase 4 needs these corrections as labelled examples.

## Decision

- `POST /api/v1/requests/submit` takes an optional `corrections` object:
  `{"need_type": <ResourceType>, "location": "<place>"}`, either field or both. Those are the only
  fields the dialog lets the reporter correct. Unknown fields, an empty object, a blank location or
  a need type that isn't a `ResourceType` are 422. `confirmed` and `preview_id` are removed.
  Preview takes its own body, `CrisisMessage` (`raw_text` only), so it can't accept and ignore
  corrections.
- The pipeline runs as before; `apply_corrections` (`app/services/pipeline.py`) then:
  - replaces `need_type` (confidence 1.0, `unclear_need_type` flag dropped);
  - resolves a corrected location through `resolve_location_hybrid`, the same resolver extraction
    uses (landmark table, then Nominatim if enabled). If it can't be resolved, the text is kept
    with no coordinates and the flag `corrected_location_unresolved`;
  - adds the flag `corrected_by_reporter`;
  - scores urgency again, because the need type feeds the score.
- The request stores the corrected values: the `extraction` and `urgency_analysis` JSON and the
  indexed columns (`need_type`, `latitude`, `longitude`, `urgency_*`) that the queue and matching
  read.
- A new table `reporter_corrections` (migration 0003) keeps, per corrected request: `corrected`
  (the reporter's input as sent), `original_extraction` and `original_urgency` (what the pipeline
  produced). The raw text is a join to `crisis_requests`. That's the labelled triple Phase 4 needs:
  raw text, original values, corrected values.
- A confirmed preview still posts `{is_correct: true}` to `/feedback/user`. A corrected one doesn't
  post feedback: the correction row records it.

## Consequences

- Matching and the queue use what the reporter said, not what the pipeline guessed.
- Phase 4 can export corrections with one join, without parsing free text.
- An unresolvable corrected location leaves the request without coordinates, so `/matches` returns
  400 for it until a dispatcher has a way to set the location (not built). That's preferred over
  rejecting the report: a report shouldn't be lost because a place name isn't in the gazetteer.
- The preview and the submit run the pipeline twice (there's no stored preview), so a submit could
  in principle differ from the preview the reporter saw. The rules are deterministic, so for now it
  doesn't.

## Alternatives considered

- **Keep posting corrections to `/feedback/user`:** the request would stay wrong, and the
  correction would stay an unstructured string.
- **Store the original values in more columns on `crisis_requests`:** mixes training data into the
  operational table, and every new correctable field would need a column.
- **Keep the original extraction in `crisis_requests.extraction` and the corrected one elsewhere:**
  the queue reads the JSON payloads until Phase 6, so it would show the uncorrected values.
- **Reject an unresolvable location with 4xx:** the reporter in a crisis would have to retry.
