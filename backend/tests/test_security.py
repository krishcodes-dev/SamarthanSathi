"""The security audit's fixes (gameplan 9.5, Phase 9A): each test fails without its fix."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import get_engine
from app.models.crisis import CrisisRequest
from app.services.reporter_messages import not_a_need
from tests.factories import create_request
from tests.test_telegram import count, post, replies, update

API = "/api/v1"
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
