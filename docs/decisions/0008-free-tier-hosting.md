# 0008. Hosting on Render, Neon and Vercel free tiers

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D8, Phase 5

## Context

The project needs a live link at ₹0. `backend/render-build.sh` and `backend/runtime.txt` already
target Render. Render's free PostgreSQL expires after 30 days. The backend loads spaCy
`en_core_web_md` (currently twice), which matters against a 512 MB memory limit.

## Decision

Backend on Render Free, PostgreSQL on Neon Free, frontend on Vercel Hobby, served from a subdomain
of krishcodes.dev.

## Consequences

- Render Free sleeps after 15 minutes idle and takes about a minute to wake, so the first request is
  slow and webhook deliveries may time out (Render Starter at $7/month is the paid fix, only once
  webhooks are live).
- Memory must stay under 512 MB: load the spaCy model once (Phase 3) and check it in Phase 5.
- Neon's pooled connection string doesn't support `LISTEN/NOTIFY` (relevant to O2 in Phase 7).

## Alternatives considered

- **Render PostgreSQL:** expires after 30 days on the free plan.
- **A single VPS:** cheap but not free, and adds server maintenance.
