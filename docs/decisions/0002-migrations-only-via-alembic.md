# 0002. Schema changes only through Alembic migrations

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D2, Phase 1

## Context

Tables are created by `Base.metadata.create_all` in the app's startup (`backend/app/main.py`,
`backend/app/core/database.py`). Alembic is configured (`backend/alembic/env.py`) but has no
revisions, and until Phase 0 the root `.gitignore` ignored `alembic/versions/*.py`, so migrations
could never be committed. `create_all` can't alter existing tables, so any schema change on a
deployed database would need manual SQL.

## Decision

All schema changes go through Alembic migrations committed in `backend/alembic/versions/`. Remove
`create_all` from startup. Phase 1 creates a baseline migration from the models, and
`alembic check` must be clean.

## Consequences

- The schema is reproducible on a fresh database and on Neon.
- Every model change needs a migration in the same PR.
- Deploys run `alembic upgrade head` before starting the app.

## Alternatives considered

- **Keep `create_all`:** fine for a demo, but can't evolve a live schema.
- **Hand-written SQL scripts:** no autogenerate diff against the models and no version tracking.
