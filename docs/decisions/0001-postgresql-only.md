# 0001. PostgreSQL only

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** D1, Phase 1

## Context

The prototype tries to be portable between SQLite and PostgreSQL. It uses a `GUID` TypeDecorator
(`backend/app/models/crisis.py`), a separate `String(36)` UUID helper (`backend/app/utils/db_types.py`)
and plain `JSON`. In practice it only runs on SQLite. On PostgreSQL the String(36) foreign keys
can't reference the UUID primary key, the `GUID` type breaks multi-row inserts, and the queue sort
uses the SQLite-only `json_extract`. The dispatch lock (`SELECT … FOR UPDATE`) is ignored by SQLite,
so the concurrency guarantee only exists on PostgreSQL.

## Decision

Target PostgreSQL only. Use native `UUID(as_uuid=True)` and `JSONB`, with no SQLite-compatible types.
Local development uses Homebrew PostgreSQL (a `docker-compose.yml` is offered as an alternative);
CI uses a PostgreSQL service container.

## Consequences

- The `GUID` decorator and `UUID_STR` helper are removed in Phase 1.
- Every developer needs a local PostgreSQL; `make` targets and docker-compose make that one command.
- Tests run against PostgreSQL, so they exercise the real lock and real SQL.
- Until Phase 1 lands, the app still runs on SQLite only.

## Alternatives considered

- **Keep SQLite and PostgreSQL both working:** doubles the test matrix, and the lock can't be
  tested on SQLite. The portable types are what caused the breakage.
- **SQLite only:** no row-level locks, no concurrent writers; unsuitable for a deployed multi-user app.
