"""The security audit's fixes (gameplan 9.5, Phase 9A): each test fails without its fix."""

import json
import logging
import re
import uuid
from pathlib import Path

import pytest
from geopy.exc import GeocoderServiceError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.body_limit import MAX_BODY_BYTES, WHATSAPP_MAX_BODY_BYTES, too_large
from app.core.config import get_settings
from app.core.database import get_engine
from app.models.crisis import CrisisRequest
from app.services import geocoding
from app.services.audit import request_label
from app.services.geocoding import resolve_location_smart
from app.services.reporter_messages import not_a_need
from tests.factories import create_request
from tests.test_geocoding import use_fake
from tests.test_telegram import CHAT, count, post, replies, update

API = "/api/v1"
BACKEND = Path(__file__).resolve().parents[1]
DOCKERFILE = BACKEND / "Dockerfile"
REQUIREMENTS = BACKEND / "requirements.txt"
VERCEL_JSON = BACKEND.parent / "frontend" / "vercel.json"
PHONE = "9876543210"
REPORT = "Need 3 ambulances at Bandra Station"


async def test_a_database_error_never_carries_the_statements_values():
    """An error is logged with its message (main.py's 500 handler): the values must not be in it.
    The failure the audit found: a NUL in a message, which Postgres refuses."""
    engine = get_engine()
    try:
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError) as error:
                await conn.execute(text("SELECT CAST(:v AS text)"), {"v": f"call {PHONE} \x00"})
    finally:
        await engine.dispose()
        get_engine.cache_clear()
    assert PHONE not in str(error.value)
    assert "hidden due to hide_parameters" in str(error.value)


# ----- control characters (a NUL was a 500) -----

NUL_BODIES = [
    ("/requests/submit", {"raw_text": f"{REPORT} \x00"}),
    ("/requests/preview", {"raw_text": f"{REPORT} \x00"}),
    ("/requests/submit", {"raw_text": REPORT, "corrections": {"location": "Ban\x00dra"}}),
    ("/auth/login", {"email": "a\x00@b.c", "password": "x"}),
    (
        "/feedback/user",
        {
            "request_id": "00000000-0000-0000-0000-000000000000",
            "is_correct": False,
            "corrected_text": "\x1b[2J",
        },
    ),
]


@pytest.mark.parametrize(
    ("path", "body"), NUL_BODIES, ids=lambda v: v if isinstance(v, str) else ""
)
async def test_a_control_character_in_any_body_is_a_422(anon_client, path, body):
    response = await anon_client.post(f"{API}{path}", json=body)
    assert response.status_code == 422, response.text
    assert "control characters" in response.text


async def test_tab_and_line_breaks_are_still_text(anon_client):
    response = await anon_client.post(
        f"{API}/requests/submit", json={"raw_text": "Need 3 ambulances\r\n\tat Bandra Station"}
    )
    assert response.status_code == 201


async def test_a_staff_body_refuses_them_too(client, db_session):
    request = await create_request(db_session)
    response = await client.post(
        f"{API}/requests/{request.id}/status", json={"status": "cancelled", "reason": "spam\x00"}
    )
    assert response.status_code == 422


@pytest.mark.usefixtures("telegram_on")
async def test_a_chat_message_with_a_nul_is_refused_not_retried_forever(anon_client, db_session):
    response = await post(anon_client, update(f"{REPORT} \x00"))
    assert response.status_code == 200  # handled: Telegram doesn't retry it
    assert await count(db_session, CrisisRequest) == 0
    assert (await replies(db_session))[0].startswith(not_a_need())


# ----- the body limit (a 20 MB POST was read whole and parsed) -----


def oversized(limit: int) -> bytes:
    return b'{"raw_text": "' + b"a" * limit + b'"}'


async def test_a_body_over_the_limit_is_a_413_before_it_is_read(anon_client):
    response = await anon_client.post(
        f"{API}/requests/preview",
        content=oversized(MAX_BODY_BYTES),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json() == {"detail": too_large(MAX_BODY_BYTES)}
    assert response.headers["x-content-type-options"] == "nosniff"  # inside the headers middleware


async def test_a_body_without_a_length_is_counted_as_it_arrives(anon_client):
    async def chunks():
        for _ in range(MAX_BODY_BYTES // 1024 + 2):
            yield b" " * 1024  # JSON whitespace: valid until the limit cuts it off

    response = await anon_client.post(
        f"{API}/auth/login", content=chunks(), headers={"content-type": "application/json"}
    )
    assert "content-length" not in response.request.headers
    assert response.status_code == 413


async def test_a_webhook_without_its_secret_is_also_capped(anon_client):
    response = await anon_client.post(
        f"{API}/channels/telegram/webhook", content=oversized(MAX_BODY_BYTES)
    )
    assert response.status_code == 413


async def test_whatsapp_takes_metas_largest_payload_and_no_more(anon_client):
    path = f"{API}/channels/whatsapp/webhook"
    under = await anon_client.post(path, content=oversized(WHATSAPP_MAX_BODY_BYTES - 64))
    over = await anon_client.post(path, content=oversized(WHATSAPP_MAX_BODY_BYTES))
    assert under.status_code == 404  # the channel is off in tests: past the limit, to the route
    assert over.status_code == 413


async def test_a_body_under_the_limit_goes_through(anon_client):
    response = await anon_client.post(f"{API}/requests/preview", json={"raw_text": REPORT})
    assert response.status_code == 200


# ----- masking: the extraction can copy a phone number into the place or the count -----


async def test_no_phone_number_in_any_field_of_a_request(client, db_session):
    """'Need rescue for 9876543210 people' made affected_count the number, unmasked."""
    request = await create_request(
        db_session,
        extraction={
            "need_type": "rescue",
            "location": f"Room {PHONE}",
            "affected_count": PHONE,
            "contact": PHONE,
        },
    )
    detail = await client.get(f"{API}/requests/{request.id}")
    queue = await client.get(f"{API}/requests/queue")
    for response in (detail, queue):
        assert response.status_code == 200
        assert PHONE not in response.text
    extraction = detail.json()["extraction"]
    assert extraction["affected_count"] == "••••••••10"
    assert extraction["location"] == "Room ••••••••10"


async def test_a_pin_code_in_a_request_is_not_masked_but_its_phone_is(client, db_session):
    request = await create_request(
        db_session,
        extraction={"need_type": "rescue", "location": "Andheri West 400053", "contact": PHONE},
    )
    extraction = (await client.get(f"{API}/requests/{request.id}")).json()["extraction"]
    assert extraction["location"] == "Andheri West 400053"
    assert extraction["contact"] == "••••••••10"


def test_a_request_label_masks_a_phone_number_in_its_place():
    """The audit log's and a resource's dispatch history's name for a request."""
    assert request_label("medical", f"Room {PHONE}") == "Medical · Room ••••••••10"


# ----- the logs: no sender and no typed text (docs/privacy.md) -----


def test_a_geocoder_failure_logs_neither_the_place_nor_geopys_message(monkeypatch, caplog):
    place = f"room {PHONE}"
    failure = GeocoderServiceError(f"https://nominatim.example/search?q={place}")
    use_fake(monkeypatch, {f"{place}, mumbai, india": failure})
    monkeypatch.setattr(get_settings(), "GEOCODING_EXTERNAL_ENABLED", True)
    geocoding._geocode.cache_clear()
    with caplog.at_level(logging.WARNING):
        assert resolve_location_smart(place) is None
    geocoding._geocode.cache_clear()
    assert caplog.records, "the failure is still logged"
    assert all(PHONE not in r.getMessage() for r in caplog.records)


@pytest.mark.usefixtures("telegram_on")
async def test_a_telegram_conflict_logs_no_chat_id(anon_client, caplog):
    await post(anon_client, update(REPORT))
    with caplog.at_level(logging.WARNING):
        await post(anon_client, update(f"{REPORT} again"))  # the same message id, another text
    assert any("another text" in r.getMessage() for r in caplog.records)
    assert all(str(CHAT) not in r.getMessage() for r in caplog.records)


# ----- unknown fields and unbounded text (the feedback forms stored any length) -----


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/requests/submit", {"raw_text": REPORT, "status": "fulfilled"}),
        ("/requests/preview", {"raw_text": REPORT, "debug": True}),
        ("/feedback/user", {"request_id": str(uuid.uuid4()), "is_correct": True, "extra": 1}),
    ],
    ids=["submit", "preview", "feedback"],
)
async def test_an_unknown_field_is_refused(anon_client, path, body):
    response = await anon_client.post(f"{API}{path}", json=body)
    assert response.status_code == 422
    assert "extra_forbidden" in response.text


async def test_feedback_text_is_bounded(client, db_session):
    request = await create_request(db_session)
    reporter = await client.post(
        f"{API}/feedback/user",
        json={"request_id": str(request.id), "is_correct": False, "corrected_text": "a" * 5001},
    )
    dispatcher = await client.post(
        f"{API}/feedback/dispatcher", json={"request_id": str(request.id), "comment": "a" * 2001}
    )
    assert (reporter.status_code, dispatcher.status_code) == (422, 422)


# ----- what the image is built from -----


def test_the_image_and_the_model_are_pinned_by_hash():
    """A tag or a release URL can be moved to other bytes; a digest or a hash can't."""
    from_line = next(
        line for line in DOCKERFILE.read_text().splitlines() if line.startswith("FROM")
    )
    assert re.fullmatch(r"FROM python:3\.11-slim@sha256:[0-9a-f]{64}", from_line)
    model = next(line for line in REQUIREMENTS.read_text().splitlines() if "en_core_web_md" in line)
    assert re.search(r"\.whl#sha256=[0-9a-f]{64}$", model)


# ----- the dashboard's headers (frontend/vercel.json) -----


def test_the_dashboard_headers_stay_strict():
    """ZAP's baseline wanted a Permissions-Policy and COOP; the CSP must never loosen."""
    blocks = json.loads(VERCEL_JSON.read_text())["headers"]
    headers = {h["key"]: h["value"] for block in blocks for h in block["headers"]}
    csp = headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    # Images: our own, and Stadia's map tiles (ADR 0038); nothing else, and no data: URLs.
    directives = dict(d.strip().split(" ", 1) for d in csp.split(";") if d.strip())
    assert directives["img-src"] == "'self' https://tiles.stadiamaps.com"
    # The pages send no Referer; only the tile layer sends its origin (strict-origin, ADR 0038).
    assert headers["Referrer-Policy"] == "no-referrer"
    # Exactly these: a feature Chrome doesn't know (interest-cohort, FLoC's) logs an error per page.
    assert headers["Permissions-Policy"] == (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    )
    assert headers["Cross-Origin-Opener-Policy"] == "same-origin"
