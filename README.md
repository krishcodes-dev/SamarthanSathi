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

- It runs locally on SQLite. PostgreSQL support is the next phase.
- Extraction and urgency scoring are rule-based (keywords, regex, spaCy NER and word vectors). Their
  accuracy hasn't been measured yet.
- There is no authentication, no deployment and no automated test suite yet.
- Known bugs are listed in [docs/architecture.md](docs/architecture.md#known-gaps) and
  [docs/api.md](docs/api.md).

## Stack

FastAPI, async SQLAlchemy 2.0, Pydantic v2, spaCy 3.7 (`en_core_web_md`), geopy/Nominatim ·
React 18, Vite, Zustand, Tailwind CSS.

## Run it locally

Requires Python 3.11, Node 20+ and `make`.

```bash
make setup-backend     # creates backend/.venv, installs requirements and the spaCy model
make setup-frontend    # npm ci
make dev-backend       # API on http://localhost:8000 (SQLite at backend/local.db)
```

The first boot creates the tables. In a second terminal, load the demo resources once:

```bash
cd backend && DATABASE_URL=sqlite+aiosqlite:///./local.db .venv/bin/python seed_resources.py
```

Then start the dashboard and open http://localhost:5173/dashboard:

```bash
make dev-frontend
```

Use "Simulate Request" to submit a message, then "Find Resources" and "Dispatch Resource" on a
queue item. Locations outside the built-in landmark list are looked up on OpenStreetMap Nominatim,
which needs network access.

Other commands: `make format`, `make lint`, `make build-frontend`.

## Docs

- [docs/gameplan.md](docs/gameplan.md): rebuild plan and phases
- [docs/architecture.md](docs/architecture.md): current system, known gaps, target architecture
- [docs/api.md](docs/api.md): HTTP API reference
- [docs/decisions/](docs/decisions/): architecture decision records
