# 0022. One Docker container on Render that migrates at startup

- **Status:** Accepted
- **Date:** 2026-12-09
- **Gameplan ref:** D8, Phase 5.1–5.2

## Context

ADR 0008 chose Render Free for the API, Neon Free for PostgreSQL and Vercel for the dashboard.
Render Free gives one instance with 512 MB of memory, sleeps after 15 idle minutes, and has **no
pre-deploy command**, so there is no platform step to run `alembic upgrade head` before the new
code starts. The old `render-build.sh` / `runtime.txt` setup installed packages at build time and
never migrated. Neon hands out connection strings like
`postgresql://…@host/db?sslmode=require&channel_binding=require`, which asyncpg refuses as is.

## Decision

- The API ships as one image, `backend/Dockerfile`: `python:3.11-slim`, `requirements.txt` with the
  pinned spaCy model wheel installed at build time, code owned by root and run as an unprivileged
  user, a **single uvicorn worker** on `$PORT`.
- The container's command is `alembic upgrade head && exec uvicorn …`: migrations run at every
  start, before the app serves anything. A failed migration means the container exits and Render
  keeps the previous deploy live.
- `render.yaml` is a Blueprint for one free web service (Docker runtime, Singapore, health check
  `/health/live`, see the Phase 5B amendment below; deploys each push to `main` once CI passes). `render-build.sh` and `runtime.txt` are
  deleted.
- **Addresses:** the dashboard is `https://samarthansathi.krishcodes.dev` (Vercel) and the API is
  `https://api.samarthansathi.krishcodes.dev` (Render custom domain, in `render.yaml`), each one
  CNAME record at Namecheap. `CORS_ORIGINS` lists only the dashboard's address.
  **Why the API isn't left on `….onrender.com`:** `onrender.com` is on the Public Suffix List, so
  each `x.onrender.com` is a site of its own, and a page on krishcodes.dev calling it is
  *cross-site*. The refresh token planned for Phase 7 lives in an httpOnly cookie; set by an
  onrender.com API for a krishcodes.dev page it would be a third-party cookie, which Safari blocks by
  default (and other browsers are moving the same way). With both on krishcodes.dev the two are
  *same-site* (cross-origin, so CORS still applies), and the cookie can be `SameSite=Lax`, a
  first-party cookie every browser accepts. Render's Hobby workspace includes 2 custom domains;
  this uses 1.
- `DATABASE_URL` may be any PostgreSQL URL. Settings store it in asyncpg form (`to_asyncpg_url`:
  `sslmode` → `ssl`, `channel_binding` dropped); Alembic converts it to psycopg2 form
  (`to_psycopg2_url`: `ssl` → `sslmode`). So the Neon string is pasted unchanged.
- CI's `docker` job builds the image, runs it with `--memory 512m` against Postgres 18, seeds,
  runs `backend/scripts/smoke.sh`, and fails if the container's cgroup memory peak is above 450 MiB.

## Consequences

- **Risk: one instance only.** Every starting container migrates. With two or more instances,
  two new containers could run the same migration at the same moment, and one would fail halfway or
  block the other. Render Free has exactly one instance, so only one container ever starts at a
  time. Before scaling out, migrations must move to a pre-deploy command (paid plans) or a
  separate one-off job.
- A migration that breaks the old code is still dangerous: during a deploy the old container serves
  traffic while the new one migrates. Migrations must stay backwards compatible for one deploy.
- Startup is slower by the migration check (well under a second when there is nothing to do), on
  top of loading spaCy. Cold starts after sleep take about a minute in total.
- Channel binding is not used by either driver against Neon; the connection is still TLS
  (`ssl=require` / `sslmode=require`). Certificates are not verified (`require`, as Neon's string
  asks); `verify-full` can be put in the URL if wanted.
- Memory measured in CI: see the `docker` job's summary (Phase 5A report).

## Amendment (Phase 5B, 2026-12-10): Render's health check doesn't touch the database

Render probes the health check path every few seconds while the service is up. `/health` runs
`SELECT 1`, so pointing Render at it kept Neon's compute awake for as long as the API was, including
the 15 idle minutes before Render puts the API to sleep, and Neon Free's 100 compute-hours a month
(gameplan §3) can't afford that. Render now probes **`GET /health/live`**: no database call, not in
the OpenAPI schema, not rate-limited, `200 {"status": "alive"}` whenever the process answers.
`/health` keeps its spaCy and database checks unchanged for people, the dashboard and
`scripts/smoke.sh`.

Trade-off: Render no longer notices a lost database connection by itself, so a deploy whose
`DATABASE_URL` is wrong still goes live (the container's `alembic upgrade head` fails first on a
bad URL in most cases, so the gap is a database that goes away after startup). `/health` still
reports it, and the dashboard shows it.

## Alternatives considered

- **API on its `….onrender.com` address:** works today (no cookies yet), but makes the Phase 7
  refresh cookie third-party (see Decision). Moving later would mean changing the dashboard's build,
  CORS and DNS at the same time as auth.

- **Native Python runtime with `render-build.sh`:** no control over the system image, no local way
  to reproduce the production environment, and still no migration step.
- **Migrate from GitHub Actions before each deploy:** needs the production URL in GitHub and a
  deploy hook to order the two; the nightly reset workflow already migrates, but a deploy can land
  between resets.
- **Multi-stage build:** every dependency installs from a wheel, so there is no build toolchain to
  leave behind; a second stage saved nothing.
- **Several uvicorn workers:** each loads its own spaCy model (memory) and keeps its own rate-limit
  counters (ADR 0023).
