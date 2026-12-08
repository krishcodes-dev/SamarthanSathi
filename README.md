# SamarthanSathi

A crisis-request triage system for Mumbai. A dispatcher receives free-text SOS messages
("Need 50 blankets near Andheri station, 20 families affected"). The backend extracts the need,
quantity, location and contact, scores urgency on a five-level scale (U1 critical to U5 minimal),
ranks nearby resources of the right type, and records dispatches. Dispatch takes a row lock on the
resource so two dispatchers can't both take the last units; that lock only has an effect on
PostgreSQL.

## Status

**Mid-rebuild.** This started as a February 2026 hackathon prototype and is being rebuilt in phases
(see [docs/gameplan.md](docs/gameplan.md)). Today:

- It runs locally on PostgreSQL, with the schema managed by Alembic migrations.
- Extraction and urgency scoring are rule-based (keywords, regex, spaCy NER and word vectors). Their
  accuracy hasn't been measured yet.
- There is no authentication and no deployment yet. A pytest suite runs in CI on every pull request;
  tests for known bugs are marked `xfail` until their fix lands.
- Known bugs are listed in [docs/architecture.md](docs/architecture.md#known-gaps) and
  [docs/api.md](docs/api.md).

## Stack

FastAPI, async SQLAlchemy 2.0, Pydantic v2, spaCy 3.7 (`en_core_web_md`), geopy/Nominatim ·
React 18, Vite, Zustand, Tailwind CSS.

## Run it locally

Requires Python 3.11, Node 20.19+ (`frontend/.nvmrc` pins 24), PostgreSQL and `make`.
Without a local PostgreSQL, `docker compose up -d` starts one (see `docker-compose.yml`).

```bash
make setup-backend     # creates backend/.venv, installs requirements (incl. the spaCy model)
make setup-frontend    # npm ci
cp backend/.env.example backend/.env   # then set DATABASE_URL for your PostgreSQL
make db-reset          # drop + create samarthansathi_dev/_test, migrate, seed 33 demo resources
make dev-backend       # API on http://localhost:8000
make dev-frontend      # dashboard on http://localhost:5173/dashboard
```

Use "Simulate Request" to submit a message, then "Find Resources" and "Dispatch Resource" on a
queue item. Locations outside the built-in landmark list are looked up on OpenStreetMap Nominatim,
which needs network access.

Other commands: `make test` (pytest on `samarthansathi_test`, with coverage), `make db-migrate`,
`make db-seed` (safe to re-run), `make format`, `make lint`,
`make build-frontend`.

## Docs

- [docs/gameplan.md](docs/gameplan.md): rebuild plan and phases
- [docs/architecture.md](docs/architecture.md): current system, known gaps, target architecture
- [docs/api.md](docs/api.md): HTTP API reference
- [docs/decisions/](docs/decisions/): architecture decision records
