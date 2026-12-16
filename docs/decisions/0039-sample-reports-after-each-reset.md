# 0039. Sample reports after each demo reset

- **Status:** Accepted
- **Date:** 2026-12-16
- **Gameplan ref:** Phase 9D, Part E

## Context

The nightly reset (`backend/reset_demo.py`) empties every table and seeds the 33 resources and the
two demo accounts. Until someone sends a report, the dashboard shows an empty queue: a visitor
signing in as the dispatcher sees no urgency chips, no map pins and nothing to dispatch, and has to
write a report first to see any of it.

## Decision

After its one-transaction truncate and seed, the reset sends six sample reports through
`app.services.intake.intake`, the same entry point the web form uses (channel `web`, a fixed
`client_message_id` each: `demo-sample-1` … `demo-sample-6`). They are invented messages: no real
person, organisation or phone number. They cover U1 to U4 and five needs (medical, rescue, water,
food, shelter), each one the seed stocks, so every sample can be dispatched; and each place is in the local gazetteer (`MUMBAI_LANDMARKS`), so the reset never
calls the geocoder. Nothing is dispatched: the queue starts with all six open.

The dashboard says, beside the queue's count, that the queue starts with a few sample reports
after each reset; the README says so too.

## Consequences

- The samples are scored by the live rules, not by stored values: if the rules ever change (behind
  a new held-out set, ADR 0021), the samples follow. The test
  (`tests/test_deploy.py::test_the_reset_leaves_the_six_sample_reports_scored_by_the_rules_twice_over`)
  pins what the rules make of them, runs the reset twice to show it leaves six (not twelve), and
  turns the geocoder on with a stub that fails the test if any sample reaches it.
- Intake commits once per report, so the samples are written after the reset's own commit. A
  failure there leaves the reset done and the queue with fewer samples; the next night starts
  again from nothing.
- The reset now imports the pipeline and loads spaCy; the workflow already installs
  `requirements.txt`, which pins the model.
- `make db-reset` (local) still seeds no requests; `python reset_demo.py` does.
- The six samples also mark a complete reset. GitHub starts the scheduled runs 11 to 18 hours
  late (10 to 16 December 2026: between 14:39 and 21:43 IST; on 16 December at 15:01 and 15:27
  IST, after a run by hand at 14:23), so the two slots wiped the demo twice in an afternoon. On
  `schedule` events only, the workflow sets `DEMO_RESET_SKIP_WITHIN_HOURS=12`: if all six
  `demo-sample-N` rows in `inbound_messages` were received in the last 12 hours, the run logs why
  and when the last reset finished, changes nothing and exits 0. Fewer than six resets again. A
  run by hand always resets. This needs no new table and no extra GitHub permission (reading past
  runs through the API would need `actions: read`).

## Alternatives considered

- **Insert finished rows from the seed:** faster, but the urgency, need and place would be values
  typed by hand, not what the system makes of the text, and could drift from the rules.
- **Sample reports from the NLP test or dev sets:** the test set is spent and must never be
  used for anything (CLAUDE.md); dev texts were written to probe the rules, not to read well in a
  demo.
- **Some samples dispatched:** shows more of the flow, but leaves stock changed and audit events
  written by nobody; a visitor dispatching one themselves shows it better.
