# 0012. Settings and database engine are built on first use

- **Status:** Accepted
- **Date:** 2026-12-08
- **Gameplan ref:** Phase 1 (step 1.2)

## Context

`app/core/config.py` used to create `settings = Settings()` at import, and `app/core/database.py`
created the engine at import. `DATABASE_URL` is required, so importing almost any module (models,
services, schemas, the old test scripts) failed without it. That makes unit tests of pure logic
depend on database configuration. It also ties settings to import order, which makes tests hard
to point at a different database.

## Decision

- `get_settings()` in `app/core/config.py` builds `Settings` on first call and caches it with
  `functools.lru_cache`. Tests can call `get_settings.cache_clear()` after changing the environment.
- `get_engine()` and `get_sessionmaker()` in `app/core/database.py` are cached the same way and
  are created on first use. `get_db` uses them.
- `app/main.py` is the only module that calls `get_settings()` at import. Uvicorn needs a built
  app object, and CORS origins, the debug flag and the API prefix are needed to build it.
- `.env` is read from `backend/.env` resolved relative to `config.py`, not the working directory.

## Consequences

- Models, schemas and services import without `DATABASE_URL`, so pure-logic tests don't need a
  database.
- A missing `DATABASE_URL` still fails loudly, on first use instead of on import.
- The cached engine belongs to the event loop that first uses it. Tests that create their own loop
  should dispose of it (`await get_engine().dispose()`) or clear the caches.

## Alternatives considered

- **App factory (`create_app()`) with `uvicorn --factory`:** also keeps `app.main` importable, but
  changes the run command everywhere (Makefile, Render). Can be adopted later if tests need it.
- **Make `DATABASE_URL` optional:** hides misconfiguration until the first query.
- **FastAPI dependency `Depends(get_settings)` everywhere:** more plumbing for no gain at this size.
