# Developer commands. Run from the repo root. Database targets arrive in Phase 1.

PYTHON ?= python3.11
VENV := backend/.venv
BIN := $(VENV)/bin
# `spacy download en_core_web_md` returns 404 with spaCy 3.7.4, so install the pinned wheel.
SPACY_MODEL_URL := https://github.com/explosion/spacy-models/releases/download/en_core_web_md-3.7.1/en_core_web_md-3.7.1-py3-none-any.whl
# SQLite until Phase 1 moves the app to PostgreSQL. Path is relative to backend/.
DATABASE_URL ?= sqlite+aiosqlite:///./local.db

.PHONY: help setup-backend setup-frontend dev-backend dev-frontend format lint build-frontend

help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1

setup-backend:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r backend/requirements.txt -r backend/requirements-dev.txt
	$(BIN)/pip install $(SPACY_MODEL_URL)

setup-frontend:
	cd frontend && npm ci

dev-backend:
	cd backend && DATABASE_URL='$(DATABASE_URL)' .venv/bin/uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

format:
	$(BIN)/ruff format --config backend/pyproject.toml backend
	cd frontend && npm run format

# Reports problems without failing; lint becomes a gate in Phase 3.
lint:
	-$(BIN)/ruff check --config backend/pyproject.toml backend
	-cd frontend && npm run lint

build-frontend:
	cd frontend && npm run build
