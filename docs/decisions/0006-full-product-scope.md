# 0006. Scope is the full product

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D6, gameplan §1 and §4

## Context

The prototype covers one path: a dispatcher-simulated message, a queue, matches and a dispatch. The
landing page implies more (live system, WhatsApp/SMS intake) than the code does.

## Decision

Build the full product described in gameplan §1: citizen intake on web, Telegram and WhatsApp with
reference codes and status updates; dispatcher login, a live queue and multi-step partial dispatch;
admin management of providers and resources; PostgreSQL, migrations, tests, CI and a live
deployment; measured NLP. Anything that costs money is flagged and must have a free path.

## Consequences

- Phases 6–8 add lifecycle, auth and intake work after the v1 milestone (ADR 0010).
- Every paid option (always-on hosting, WhatsApp production number, LLM calls) stays optional.

## Alternatives considered

- **Polish the prototype only:** quicker, but leaves the product incomplete and the claims unbacked.
