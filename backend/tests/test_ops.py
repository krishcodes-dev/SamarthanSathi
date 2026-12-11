"""Operations (Phase 3.5): health, the 500 handler, logging, and one spaCy model."""

import ast
import json
import logging
import sys
from pathlib import Path

import pytest

from app.api.routes import preview
from app.core.database import get_db
from app.main import app
from app.services import extraction
from app.utils.logger import JsonFormatter, configure_logging
from tests.factories import create_request, create_resource

API = "/api/v1"
APP_DIR = Path(__file__).resolve().parents[1] / "app"
HEALTHY = {"status": "healthy", "dependencies": {"spacy": "loaded", "database": "connected"}}


# ----- health -----


def test_health_route_is_defined_once():
    # Served from app/api/health.py's router, included once, at the root.
    defined = [p.name for p in APP_DIR.rglob("*.py") if '.get("/health"' in p.read_text()]
    assert defined == ["health.py"]


async def test_health_reports_a_missing_spacy_model(client, monkeypatch):
    monkeypatch.setattr(extraction, "nlp", None)
    response = await client.get("/health")
    assert response.status_code == 503 and response.json() == {"detail": "Unhealthy: spacy"}


async def test_health_is_200_when_everything_is_up(client):
    response = await client.get("/health")
    assert response.status_code == 200 and response.json() == HEALTHY


async def test_health_is_503_when_the_database_fails(client, db_session, monkeypatch):
    async def broken(*args, **kwargs):
        raise ConnectionRefusedError("password=hunter2")  # must not reach the response

    monkeypatch.setattr(db_session, "execute", broken)
    response = await client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Unhealthy: database"}


async def test_health_live_answers_without_the_database(client):
    # Render's probe: it must not open a session, so it answers even when get_db can't.
    async def no_database():
        raise ConnectionRefusedError("database down")
        yield  # pragma: no cover - makes this an async generator, like get_db

    app.dependency_overrides[get_db] = no_database
    response = await client.get("/health/live")
    assert response.status_code == 200 and response.json() == {"status": "alive"}
    assert (await client.get("/health")).status_code == 500  # the override does bite /health


def test_render_probes_the_route_without_the_database():
    render_yaml = (APP_DIR.parent.parent / "render.yaml").read_text()
    assert "    healthCheckPath: /health/live" in render_yaml.splitlines()


def test_health_live_is_not_in_the_openapi_schema():
    assert "/health/live" not in app.openapi()["paths"]


# ----- unhandled errors -----


async def test_unexpected_error_is_a_generic_500_with_the_traceback_logged(
    client, monkeypatch, caplog
):
    def explode(text):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(preview, "analyze_message", explode)
    with caplog.at_level(logging.ERROR):
        response = await client.post(
            f"{API}/requests/preview", json={"raw_text": "Need water near Bandra Station"}
        )
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "secret" not in response.text
    logged = [r for r in caplog.records if r.exc_info]
    assert logged and "secret internals" in str(logged[0].exc_info[1])


def test_app_is_not_in_debug_mode():
    # Starlette's debug mode returns tracebacks even with a 500 handler registered.
    assert app.debug is False


# ----- one spaCy model -----


def test_spacy_is_loaded_in_one_place_only():
    loads = [
        path.relative_to(APP_DIR).as_posix()
        for path in APP_DIR.rglob("*.py")
        if "spacy.load(" in path.read_text()
    ]
    assert loads == ["services/extraction.py"]


# ----- logging -----


@pytest.fixture
def restore_root_handlers():
    root = logging.getLogger()
    saved = root.handlers[:]
    yield
    root.handlers = saved


@pytest.mark.usefixtures("restore_root_handlers")
def test_logs_go_to_stdout_only():
    configure_logging()
    handlers = logging.getLogger().handlers
    assert len(handlers) == 1 and handlers[0].stream is sys.stdout
    assert isinstance(handlers[0].formatter, JsonFormatter)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        assert logging.getLogger(name).handlers == [] and logging.getLogger(name).propagate
    all_handlers = [
        h for lg in logging.Logger.manager.loggerDict.values() for h in getattr(lg, "handlers", [])
    ]
    assert not any(isinstance(h, logging.FileHandler) for h in all_handlers)


def test_json_formatter_includes_fields_and_traceback():
    try:
        raise ValueError("bad")
    except ValueError:
        record = logging.getLogger("t").makeRecord(
            "t",
            logging.ERROR,
            __file__,
            1,
            "msg %s",
            ("x",),
            sys.exc_info(),
            extra={"fields": {"event": "e", "n": 1}},
        )
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "msg x" and entry["level"] == "ERROR"
    assert entry["event"] == "e" and entry["n"] == 1
    assert "ValueError: bad" in entry["traceback"]


def test_app_code_has_no_print_calls():
    offenders = [
        f"{path.relative_to(APP_DIR)}:{node.lineno}"
        for path in APP_DIR.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print"
    ]
    assert offenders == []


async def test_successful_dispatch_is_logged(client, db_session, caplog):
    request = await create_request(db_session)
    resource = await create_resource(db_session)
    with caplog.at_level(logging.INFO, logger="samarthansathi"):
        response = await client.post(
            f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": 2}
        )
    assert response.status_code == 201
    events = [r.fields for r in caplog.records if r.getMessage() == "resource_dispatched"]
    assert events == [
        {
            "event": "resource_dispatched",
            "request_id": str(request.id),
            "resource_id": str(resource.id),
            "quantity": 2,
            "distance_km": 0.0,
        }
    ]


async def test_failed_dispatch_is_not_logged(client, db_session, caplog):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=1)
    resource_id = resource.id
    with caplog.at_level(logging.INFO, logger="samarthansathi"):
        await client.post(
            f"{API}/requests/{request.id}/dispatch/{resource_id}", params={"quantity": 5}
        )
    assert not [r for r in caplog.records if r.getMessage() == "resource_dispatched"]


# Bandra Station resolves locally; the number is in two spellings to catch partial leaks.
PHONE_MESSAGE = (
    "Medical emergency at Bandra Station, need ambulance, call 9876543210 or +91 98765 43210"
)
PHONE_FRAGMENTS = ("9876543210", "98765 43210", "98765")


async def test_submitted_message_text_and_phone_never_reach_the_logs(client, caplog):
    with caplog.at_level(logging.DEBUG):
        response = await client.post(f"{API}/requests/submit", json={"raw_text": PHONE_MESSAGE})
    assert response.status_code == 201
    assert response.json()["extraction"]["contact"]  # the number was there to leak
    formatted = [JsonFormatter().format(record) for record in caplog.records]
    assert any("request_processed" in line for line in formatted)
    for line in formatted:
        assert not any(fragment in line for fragment in PHONE_FRAGMENTS), line
        assert "Medical emergency" not in line


async def test_request_processed_event_has_only_metadata(client, caplog):
    with caplog.at_level(logging.INFO, logger="samarthansathi"):
        response = await client.post(f"{API}/requests/submit", json={"raw_text": PHONE_MESSAGE})
    events = [r.fields for r in caplog.records if r.getMessage() == "request_processed"]
    assert events == [
        {
            "event": "request_processed",
            "request_id": response.json()["id"],
            "channel": "web",
            "need_type": "medical",
            "urgency_level": response.json()["urgency_analysis"]["level"],
            "message_length": len(PHONE_MESSAGE),
        }
    ]
