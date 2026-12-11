"""The public status lookup (gameplan 8.2): only the code, the status and when it changed."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core import rate_limit
from app.models.crisis import RequestStatus
from app.services.lifecycle import audit_event
from app.services.reporter_messages import MERGED_NOTE, STATUS_SENTENCE
from tests.factories import create_request

API = "/api/v1"
CODE = "10AB-CD10"
NOT_FOUND = {"detail": "No report has this code. Check it and try again."}
PHONE_TEXT = "Rescue needed at Kurla West, water rising, call 9876543210"
FIELDS = {"code", "status", "status_changed_at", "merged", "sentence", "merged_note"}
# What duplicate maps to, and every other status as itself.
SHOWN = [s for s in RequestStatus if s is not RequestStatus.DUPLICATE]


@pytest.mark.parametrize("status", SHOWN)
async def test_each_status_with_when_it_was_set(anon_client, db_session, status):
    request = await create_request(
        db_session, reference_code=CODE, status=status, raw_text=PHONE_TEXT
    )
    response = await anon_client.get(f"{API}/status/{CODE}")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == FIELDS
    assert body["code"] == CODE and body["status"] == status.value and body["merged"] is False
    # The sentence comes from the API, the one wording for every channel; no merged note.
    assert body["sentence"] == STATUS_SENTENCE[status] and body["merged_note"] is None
    # Never changed: the time it arrived.
    assert datetime.fromisoformat(body["status_changed_at"]) == request.created_at


async def test_the_time_is_the_last_status_change(anon_client, db_session):
    request = await create_request(db_session, reference_code=CODE)
    changed = datetime.now(UTC) + timedelta(minutes=5)
    for when, action in [
        (changed - timedelta(minutes=1), "status_changed"),
        (changed, "status_changed"),
        (changed + timedelta(minutes=1), "quantity_corrected"),
    ]:
        event = audit_event(action, request.id, {}, {}, actor=None)
        event.occurred_at = when
        db_session.add(event)
    await db_session.commit()
    body = (await anon_client.get(f"{API}/status/{CODE}")).json()
    assert datetime.fromisoformat(body["status_changed_at"]) == changed


async def test_a_duplicate_shows_its_original_without_the_originals_code(anon_client, db_session):
    original = await create_request(db_session, status=RequestStatus.IN_PROGRESS)
    await create_request(
        db_session,
        reference_code=CODE,
        status=RequestStatus.DUPLICATE,
        duplicate_of=original.id,
    )
    response = await anon_client.get(f"{API}/status/{CODE}")
    assert response.json() == {
        "code": CODE,
        "status": "in_progress",
        "status_changed_at": response.json()["status_changed_at"],
        "merged": True,
        "sentence": "Help is on the way.",
        "merged_note": MERGED_NOTE,
    }
    assert original.reference_code not in response.text
    assert datetime.fromisoformat(response.json()["status_changed_at"]) == original.created_at


async def test_nothing_about_the_report_itself_is_returned(anon_client, db_session):
    await create_request(
        db_session,
        reference_code=CODE,
        raw_text=PHONE_TEXT,
        extraction={"need_type": "rescue", "location": "Kurla West", "contact": "+919876543210"},
        need_type="rescue",
    )
    response = await anon_client.get(f"{API}/status/{CODE}")
    assert set(response.json()) == FIELDS
    for leak in ("Kurla", "rescue", "water", "98765", "43210", "+91"):
        assert leak not in response.text


@pytest.mark.parametrize("typed", ["10ab-cd10", "10ABCD10", "10abcd10", "IOAB-CDLO", "ioabcdlo"])
async def test_a_code_is_found_however_it_was_typed(anon_client, db_session, typed):
    await create_request(db_session, reference_code=CODE)
    response = await anon_client.get(f"{API}/status/{typed}")
    assert response.status_code == 200 and response.json()["code"] == CODE


@pytest.mark.parametrize("typed", ["ZZZZ-ZZZZ", "10AB-CD1", "10AB-CDU0", "hello", "1" * 200])
async def test_unknown_and_malformed_codes_get_one_generic_404(anon_client, db_session, typed):
    await create_request(db_session, reference_code=CODE)
    response = await anon_client.get(f"{API}/status/{typed}")
    assert response.status_code == 404 and response.json() == NOT_FOUND


async def test_the_lookup_is_rate_limited_per_ip(anon_client, db_session):
    await create_request(db_session, reference_code=CODE)
    assert rate_limit.STATUS_LOOKUP_PER_MINUTE == 30
    codes = [(await anon_client.get(f"{API}/status/{CODE}")).status_code for _ in range(30)]
    assert codes == [200] * 30
    # 404s count too: that is what stops guessing.
    over = await anon_client.get(f"{API}/status/ZZZZ-ZZZZ")
    assert over.status_code == 429 and "retry-after" in over.headers


async def test_a_signed_in_caller_gets_the_same_answer(client, db_session):
    await create_request(db_session, reference_code=CODE)
    assert set((await client.get(f"{API}/status/{CODE}")).json()) == FIELDS
