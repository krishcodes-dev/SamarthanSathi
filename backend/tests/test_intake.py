"""
Intake (gameplan 8.1, ADR 0030): idempotent submits, reference codes, the dispatcher's find by code,
and phone numbers masked in every response that returns a stored request (8.6, ADR 0031).

The concurrent deliveries are in test_concurrency.py: they need committed rows.
"""

import re
import uuid

import pytest
from sqlalchemy import func, select

from app.models.crisis import (
    REFERENCE_CODE_PATTERN,
    Channel,
    CrisisRequest,
    InboundMessage,
    RequestStatus,
)
from app.services import intake as intake_module
from app.services import reference_codes
from app.services.intake import MAX_CODE_ATTEMPTS, InboundText, NoFreeCode, intake
from app.services.reference_codes import ALPHABET, CODE_CHARS, new_code, normalize
from tests.factories import create_request

API = "/api/v1"
TEXT = "Medical emergency at Bandra Station, need ambulance immediately."
PHONE_TEXT = "Medical emergency at Bandra Station, need ambulance, call +91 98765 43210"
MASKED_PHONE_TEXT = "Medical emergency at Bandra Station, need ambulance, call +•• ••••• •••10"
CONTACT = "+919876543210"
MASKED_CONTACT = "+••••••••••10"


async def count(db_session, model) -> int:
    return await db_session.scalar(select(func.count()).select_from(model))


def submit_body(text: str = TEXT, message_id: uuid.UUID | None = None, **extra) -> dict:
    body = {"raw_text": text, **extra}
    if message_id is not None:
        body["client_message_id"] = str(message_id)
    return body


# ----- idempotency -----


async def test_the_same_message_twice_makes_one_request(anon_client, db_session):
    body = submit_body(message_id=uuid.uuid4())
    first = await anon_client.post(f"{API}/requests/submit", json=body)
    again = await anon_client.post(f"{API}/requests/submit", json=body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert await count(db_session, CrisisRequest) == 1
    message = await db_session.scalar(select(InboundMessage))
    assert (message.channel, message.external_id, message.sender) == (
        Channel.WEB,
        body["client_message_id"],
        None,
    )
    assert message.request_id == uuid.UUID(first.json()["id"])


async def test_a_redelivery_doesnt_run_the_pipeline_again(anon_client, monkeypatch):
    body = submit_body(message_id=uuid.uuid4())
    assert (await anon_client.post(f"{API}/requests/submit", json=body)).status_code == 201

    def must_not_run(*args):
        raise AssertionError("the pipeline ran for a message already taken")

    monkeypatch.setattr(intake_module, "analyze_submission", must_not_run)
    assert (await anon_client.post(f"{API}/requests/submit", json=body)).status_code == 200


async def test_the_same_id_with_another_text_is_409(anon_client, db_session):
    message_id = uuid.uuid4()
    await anon_client.post(f"{API}/requests/submit", json=submit_body(message_id=message_id))
    other = submit_body("Need water at Dadar Station for 20 people", message_id=message_id)
    response = await anon_client.post(f"{API}/requests/submit", json=other)
    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Message {message_id} was already received with a different text"
    }
    assert await count(db_session, CrisisRequest) == 1


async def test_without_an_id_every_submit_creates_a_request(anon_client, db_session):
    for _ in range(2):
        assert (
            await anon_client.post(f"{API}/requests/submit", json=submit_body())
        ).status_code == 201
    # Each still gets a message row, with an id the server made.
    assert await count(db_session, CrisisRequest) == await count(db_session, InboundMessage) == 2


async def test_a_failure_after_the_request_is_written_leaves_nothing(
    anon_client, db_session, monkeypatch
):
    def fail(*args):
        raise RuntimeError("the connection dropped")

    monkeypatch.setattr(intake_module, "announce", fail)  # after both rows are written
    body = submit_body(message_id=uuid.uuid4())
    assert (await anon_client.post(f"{API}/requests/submit", json=body)).status_code == 500
    assert await count(db_session, CrisisRequest) == await count(db_session, InboundMessage) == 0

    monkeypatch.undo()
    retry = await anon_client.post(f"{API}/requests/submit", json=body)
    assert retry.status_code == 201
    assert await count(db_session, CrisisRequest) == await count(db_session, InboundMessage) == 1


async def test_an_invalid_message_records_nothing(anon_client, db_session):
    body = submit_body("hello there", message_id=uuid.uuid4())
    assert (await anon_client.post(f"{API}/requests/submit", json=body)).status_code == 400
    assert await count(db_session, InboundMessage) == 0


async def test_a_bad_client_message_id_is_422(anon_client):
    body = {"raw_text": TEXT, "client_message_id": "not-a-uuid"}
    assert (await anon_client.post(f"{API}/requests/submit", json=body)).status_code == 422


async def test_intake_records_the_channel_and_sender(db_session):
    """What 8B's Telegram adapter will call: the channel and sender go on the message row."""
    message = InboundText(Channel.TELEGRAM, "update-1", "chat-42", TEXT)
    request, created = await intake(db_session, message)
    assert created and request.channel is Channel.TELEGRAM
    again, created_again = await intake(db_session, message)
    assert (again.id, created_again) == (request.id, False)
    row = await db_session.scalar(select(InboundMessage))
    assert (row.channel, row.external_id, row.sender) == (Channel.TELEGRAM, "update-1", "chat-42")
    # The same external id on another channel is another message.
    web = await intake(db_session, InboundText(Channel.WEB, "update-1", None, TEXT))
    assert web[1] and web[0].id != request.id


# ----- reference codes -----

CODE = re.compile(REFERENCE_CODE_PATTERN)


def test_a_code_is_8_crockford_characters_as_xxxx_xxxx():
    assert ALPHABET == "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # pragma: allowlist secret
    assert len(ALPHABET) == 32
    assert set("ILOU").isdisjoint(ALPHABET)
    codes = {new_code() for _ in range(2000)}
    assert all(CODE.fullmatch(code) for code in codes)
    assert len(codes) == 2000  # random: a repeat among 2000 is about 1 in 10^6
    assert len(ALPHABET) ** CODE_CHARS > 10**12


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("10AB-CD10", "10AB-CD10"),
        ("10ab-cd10", "10AB-CD10"),  # lowercase
        ("10ABCD10", "10AB-CD10"),  # no dash
        (" 10ab cd10 ", "10AB-CD10"),  # spaces
        ("IOAB-CDLO", "10AB-CD10"),  # I and L read as 1, O as 0
        ("ioab-cdlo", "10AB-CD10"),
    ],
)
def test_a_typed_code_is_read_generously(typed, stored):
    assert normalize(typed) == stored


@pytest.mark.parametrize(
    "typed", ["", "10AB-CD1", "10AB-CD100", "10AB-CDU0", "10AB_CD10", "ü0AB-CD10"]
)
def test_a_malformed_code_is_none(typed):
    assert normalize(typed) is None


async def test_every_request_response_and_queue_item_has_its_code(client, db_session):
    submitted = (await client.post(f"{API}/requests/submit", json=submit_body())).json()
    stored = await db_session.scalar(select(CrisisRequest.reference_code))
    assert CODE.fullmatch(submitted["reference_code"]) and submitted["reference_code"] == stored
    queue = (await client.get(f"{API}/requests/queue")).json()
    assert [item["reference_code"] for item in queue] == [stored]
    shown = (await client.get(f"{API}/requests/{submitted['id']}")).json()
    assert shown["reference_code"] == stored


async def test_a_code_collision_draws_again(client, db_session, monkeypatch):
    taken = (await create_request(db_session)).reference_code
    fresh = "ZZZZ-ZZZZ"
    draws = iter([taken, taken, fresh])
    monkeypatch.setattr(intake_module, "new_code", lambda: next(draws))
    response = await client.post(f"{API}/requests/submit", json=submit_body())
    assert response.status_code == 201 and response.json()["reference_code"] == fresh


async def test_a_code_draw_that_always_collides_gives_up(db_session, monkeypatch):
    taken = (await create_request(db_session)).reference_code
    calls = []
    monkeypatch.setattr(intake_module, "new_code", lambda: calls.append(1) or taken)
    with pytest.raises(NoFreeCode):
        await intake_module.unused_code(db_session)
    assert len(calls) == MAX_CODE_ATTEMPTS


def test_the_generator_uses_secrets(monkeypatch):
    picks = iter("0123456789ABCDEF")
    monkeypatch.setattr(reference_codes.secrets, "choice", lambda alphabet: next(picks))
    assert new_code() == "0123-4567"


# ----- the dispatcher's find by code -----


@pytest.mark.parametrize("typed", ["10AB-CD10", "10abcd10", "IOAB-CDLO"])
async def test_a_dispatcher_finds_a_request_by_its_code(client, db_session, typed):
    request = await create_request(db_session, reference_code="10AB-CD10")
    response = await client.get(f"{API}/requests/by-code/{typed}")
    assert response.status_code == 200
    assert response.json()["id"] == str(request.id)
    assert response.json()["allowed_actions"] == ["correct_quantity", "cancel", "duplicate"]


@pytest.mark.parametrize("typed", ["ZZZZ-ZZZZ", "nope", "events"])
async def test_find_by_code_is_404_for_no_such_code(client, db_session, typed):
    await create_request(db_session, reference_code="10AB-CD10")
    response = await client.get(f"{API}/requests/by-code/{typed}")
    assert response.status_code == 404
    assert response.json() == {"detail": f"No request has the code {typed!r}"}


# ----- phone numbers masked in every response with a stored request -----


async def stored_with_phone(db_session) -> CrisisRequest:
    return await create_request(
        db_session,
        raw_text=PHONE_TEXT,
        extraction={"need_type": "medical", "contact": CONTACT, "location": "Bandra Station"},
        quantity=3,
    )


def assert_masked(item: dict) -> None:
    assert item["raw_text"] == MASKED_PHONE_TEXT
    assert item["extraction"]["contact"] == MASKED_CONTACT


async def test_submit_masks_its_response_and_stores_the_real_number(client, db_session):
    body = submit_body(PHONE_TEXT, message_id=uuid.uuid4())
    for expected in (201, 200):
        response = await client.post(f"{API}/requests/submit", json=body)
        assert response.status_code == expected
        assert_masked(response.json())
        assert "98765" not in response.text
    stored = await db_session.scalar(select(CrisisRequest))
    assert stored.raw_text == PHONE_TEXT and stored.extraction["contact"] == CONTACT


async def test_preview_is_not_masked(anon_client):
    response = await anon_client.post(f"{API}/requests/preview", json={"raw_text": PHONE_TEXT})
    assert response.json()["raw_text"] == PHONE_TEXT
    assert response.json()["extraction"]["contact"] == CONTACT


async def test_the_reads_mask_phone_numbers(client, db_session):
    request = await stored_with_phone(db_session)
    assert_masked((await client.get(f"{API}/requests/{request.id}")).json())
    assert_masked((await client.get(f"{API}/requests/by-code/{request.reference_code}")).json())
    (item,) = (await client.get(f"{API}/requests/queue")).json()
    assert_masked(item)


async def test_the_changes_mask_phone_numbers(client, db_session):
    request = await stored_with_phone(db_session)
    quantity = await client.post(
        f"{API}/requests/{request.id}/quantity", json={"requested_quantity": 4}
    )
    assert quantity.status_code == 200
    assert_masked(quantity.json())
    cancelled = await client.post(
        f"{API}/requests/{request.id}/status", json={"status": "cancelled", "reason": "test"}
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == RequestStatus.CANCELLED
    assert_masked(cancelled.json())


async def test_no_route_returns_a_stored_number(client, db_session):
    """A walk over every GET that takes a request id: none returns the digits."""
    request = await stored_with_phone(db_session)
    paths = ["", "/dispatches", "/events", "/matches"]
    for path in paths:
        response = await client.get(f"{API}/requests/{request.id}{path}")
        assert response.status_code == 200, path
        assert "98765" not in response.text and "43210" not in response.text, path
