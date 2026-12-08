# 0007. Intake channels: web, Telegram, WhatsApp; no SMS

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D7, Phase 8

## Context

Today the only intake is the dashboard's "Simulate Request" form. The landing page mentions
WhatsApp/SMS, but neither exists. Two-way SMS with Indian numbers isn't available to an individual:
Twilio and Plivo can't receive SMS from Indian numbers, and Indian SMS requires DLT registration,
which only India-registered businesses can do (gameplan §4).

## Decision

Support three channels through one channel-agnostic intake service: a public web page, a Telegram
bot (free) and the WhatsApp Cloud API on Meta's free test number. Drop SMS.

## Consequences

- Inbound messages need idempotency on (channel, external id), because webhooks retry.
- The WhatsApp test number allows only 5 allow-listed phones, so the public demo of that channel is
  a screen recording.
- The landing page copy must stop mentioning SMS.

## Alternatives considered

- **SMS via an aggregator:** not available for two-way use by an individual in India.
- **Web form only:** simplest, but misses the realistic channel for people in a crisis.
