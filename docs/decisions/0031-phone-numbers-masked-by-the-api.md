# 0031. Phone numbers masked by the API, not the screen

- **Status:** Accepted
- **Date:** 2026-12-11
- **Gameplan ref:** Phase 8.6

## Context

A crisis message usually carries the reporter's phone number, in the text and as the extracted
`contact`. Until now every response with a stored request returned both in full. The demo's
passwords are published on the landing page, so anyone can sign in as a dispatcher. Once Telegram
and WhatsApp arrive (8B, 8C), real people will send real numbers, and masking only in the dashboard
would still hand them to anyone who opens DevTools or calls the API.

## Decision

**Mask at the response boundary, in one place.** `services/masking.py → mask_phones` replaces
every digit of a phone number with `•` except the last 2 (`+91 98765 43210` → `+•• ••••• •••10`).
The `MaskedRequest` base of `CrisisRequestResponse` and `CrisisRequestQueueItem` applies it to
`raw_text` and `extraction.contact`, so every route that returns a stored request masks: submit
(201 and the 200 of a redelivery), the request, the queue, find by code, a status change and a
quantity correction. Nothing else changes: storage, the pipeline, the eval and the database keep
the real number.

**Text staff type is masked too**, by the same function, once per schema: a request's
`status_reason` (in `MaskedRequest`), dispatch notes (the `MaskedNotes` base of the three dispatch
schemas), and the `reason` and `notes` values inside an audit event's `changes` (`AuditEventItem`,
through `mask_changes`, which returns a copy). Only those two keys in changes: the ids beside them
must stay intact, and a UUID's first segment can be 8 digits. Names of resources and providers are
returned as typed.

**What counts as a phone number.** Whatever `phonenumbers` finds with region IN at leniency
POSSIBLE (not the default VALID, so a made-up or unassigned prefix is still caught), plus any
other run of 8 or more digits, with single spaces, dashes or dots allowed inside. Masking a long
number that isn't a phone (a reference, an account number) is acceptable; missing a phone number
isn't. Quantities, dates and flat numbers are shorter and stay. A match with fewer than 8 digits
is ignored (2026-12-17): POSSIBLE took a 6-digit PIN code ("400053", "400 069") for a number, and 8
is the shortest Indian landline without its STD code.

**Preview isn't masked.** It stores nothing and echoes the caller's own text, so a reporter can
check that their number was read correctly before sending.

**No reveal in the demo.** A dispatcher here never needs the number: the reporter is reached
through their own channel (the bot replies in 8B and 8C) or checks on their report with its code.

## Consequences

- The public demo can take real reports on Telegram and WhatsApp without publishing the senders'
  numbers to everyone who has the demo password.
- The last 2 digits are enough for a dispatcher to tell two numbers apart or confirm one a caller
  reads out, and too few to call anyone.
- A number typed into a provider's or resource's name or place is returned as typed. Those are
  public facts about a resource, not a person's contact.
- The masking regex can hide a long non-phone number in a message. Accepted.

**What a real deployment would add:** an audited reveal for named staff accounts. A route such as
`POST /requests/{id}/contact` for a role that may call reporters back, each use writing an audit
event (who, which request, when) that admins can review, and shared or demo accounts never given
that role. The masking above stays the default for every other response.

## Alternatives considered

- **Mask in the dashboard only:** protects nothing against a caller who reads the API.
- **Mask in storage** (store only the masked text): the dispatcher could never call anyone back,
  and the eval and any later re-analysis would lose the contact.
- **Drop the contact from responses:** hides that the extraction found one, which the dashboard
  shows; the masked form says "there is a number, ending 10".
- **`phonenumbers` alone:** it misses some formats and numbers it considers impossible; the digit
  run catches them, and over-masking is the safe side.
