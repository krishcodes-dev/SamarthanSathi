# Developer commands. Run from the repo root.

PYTHON ?= python3.11
VENV := backend/.venv
BIN := $(VENV)/bin
# PostgreSQL databases. createdb/dropdb use the usual libpq settings (PGHOST, PGUSER, PGPASSWORD...),
# so they work with Homebrew Postgres as-is and with docker-compose via PGHOST=localhost PGUSER=postgres.
# The app itself reads DATABASE_URL from backend/.env.
DB_NAME ?= samarthansathi_dev
TEST_DB_NAME ?= samarthansathi_test
# Eval split: dev, or test (Phase 4.5 only).
SPLIT ?= dev

.PHONY: help setup-backend setup-frontend dev-backend dev-frontend format lint build-frontend gen-api test eval eval-check \
	db-create db-drop db-migrate db-seed db-reset

help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1

setup-backend:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r backend/requirements-dev.txt  # includes requirements.txt and the spaCy model

setup-frontend:
	cd frontend && npm ci

dev-backend:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

format:
	$(BIN)/ruff format --config backend/pyproject.toml backend
	cd frontend && npm run format

# Gates, also in pre-commit and CI: ruff check, eslint and the TypeScript check.
lint:
	$(BIN)/ruff check --config backend/pyproject.toml backend
	cd frontend && npm run lint && npm run typecheck

# Runs against samarthansathi_test (create it with `make db-create`); the schema is migrated by the tests.
test:
	cd backend && .venv/bin/pytest --cov=app --cov-report=term-missing

# Checks a labelled CSV (docs/nlp-labelling.md) and says what to fix: make eval-check FILE=path.csv
eval-check:
	@test -n "$(FILE)" || { echo "Usage: make eval-check FILE=path/to/file.csv"; exit 2; }
	cd backend && .venv/bin/python -m eval.dataset "$(abspath $(FILE))"

# Scores the NLP pipeline on a labelled CSV, offline, with no database: make eval SPLIT=dev FILE=...
# METRICS_OUT=path also writes the numbers alone (no message text) for committing.
# SPLIT=test runs only with EXPECTED_SHA256 matching the file (gameplan 4.5).
eval:
	@test -n "$(FILE)" || { echo "Usage: make eval SPLIT=dev FILE=path/to/file.csv"; exit 2; }
	cd backend && .venv/bin/python -m eval.run --split $(SPLIT) \
		$(if $(EXPECTED_SHA256),--expected-sha256 $(EXPECTED_SHA256)) \
		$(if $(METRICS_OUT),--metrics-out "$(abspath $(METRICS_OUT))") "$(abspath $(FILE))"

build-frontend:
	cd frontend && npm run build

# Regenerates frontend/src/api/schema.ts from the backend's OpenAPI schema (no database needed).
gen-api:
	cd frontend && npm run gen:api

# Creates the dev and test databases if they don't exist yet.
db-create:
	@for db in $(DB_NAME) $(TEST_DB_NAME); do \
		if psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$$db'" | grep -q 1; then \
			echo "$$db already exists"; else createdb $$db && echo "created $$db"; fi; \
	done

# Drops the dev and test databases. Destroys their data.
db-drop:
	dropdb --if-exists $(DB_NAME)
	dropdb --if-exists $(TEST_DB_NAME)

db-migrate:
	cd backend && .venv/bin/alembic upgrade head

db-seed:
	cd backend && .venv/bin/python seed_resources.py

db-reset: db-drop db-create db-migrate db-seed
