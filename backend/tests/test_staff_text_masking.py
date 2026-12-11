"""
Text that staff type, masked wherever it's returned (gameplan 8.6, ADR 0031): a request's
status_reason, dispatch notes, and the reason and notes inside an audit event's changes. Stored as
typed; the ids beside them in changes untouched.
"""

import uuid

import pytest
from sqlalchemy import select

from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, DispatchLog
from app.models.user import Role
from app.services.masking import mask_changes
from tests.factories import create_request, create_resource

API = "/api/v1"
NOTES = "driver will call 98765 43210 on arrival"
MASKED_NOTES = "driver will call ••••• •••10 on arrival"
QUANTITY_REASON = "caller rang back from 9812345678"
MASKED_QUANTITY_REASON = "caller rang back from ••••••••78"
CANCEL_REASON = "spoke to 9876501234, help arrived from elsewhere"
MASKED_CANCEL_REASON = "spoke to ••••••••34, help arrived from elsewhere"
STOCK_REASON = "restocked, supplier 9123456789"
MASKED_STOCK_REASON = "restocked, supplier ••••••••89"
# A resource id whose first segment is 8 digits: masking it would break the link to the resource.
DIGIT_ID = uuid.UUID("12345678-1234-4234-8234-123456789012")
DIGITS = ("98765", "43210", "98123", "45678", "98765", "01234", "91234")


def assert_no_digits(text: str, where: str) -> None:
    for run in DIGITS:
        assert run not in text.replace(str(DIGIT_ID), ""), (where, run)


@pytest.mark.parametrize("role", [Role.ADMIN])  # admin: the stock change and the audit log too
async def test_staff_text_is_masked_on_every_route_and_stored_as_typed(client, db_session):
    request = await create_request(
        db_session,
        raw_text="Need ambulance at Bandra Station",
        extraction={"need_type": "medical", "location": "Bandra Station"},
        quantity=3,
    )
    resource = await create_resource(db_session, id=DIGIT_ID)

    dispatched = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource.id}",
        params={"quantity": 1, "notes": NOTES},
    )
    assert dispatched.status_code == 201
    assert dispatched.json()["notes"] == MASKED_NOTES
    quantity = await client.post(
        f"{API}/requests/{request.id}/quantity",
        json={"requested_quantity": 4, "reason": QUANTITY_REASON},
    )
    assert quantity.status_code == 200
    cancelled = await client.post(
        f"{API}/requests/{request.id}/status",
        json={"status": "cancelled", "reason": CANCEL_REASON},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status_reason"] == MASKED_CANCEL_REASON
    stocked = await client.post(
        f"{API}/resources/{resource.id}/stock", json={"change": 2, "reason": STOCK_REASON}
    )
    assert stocked.status_code == 200

    detail = (await client.get(f"{API}/requests/{request.id}")).json()
    assert detail["status_reason"] == MASKED_CANCEL_REASON
    by_code = (await client.get(f"{API}/requests/by-code/{request.reference_code}")).json()
    assert by_code["status_reason"] == MASKED_CANCEL_REASON
    (log,) = (await client.get(f"{API}/requests/{request.id}/dispatches")).json()
    assert log["notes"] == MASKED_NOTES
    (used,) = (await client.get(f"{API}/resources/{resource.id}/dispatches")).json()
    assert used["notes"] == MASKED_NOTES

    request_events = (await client.get(f"{API}/requests/{request.id}/events")).json()
    reasons = {(e["action"], e["changes"]["after"].get("reason")) for e in request_events}
    assert ("quantity_corrected", MASKED_QUANTITY_REASON) in reasons
    assert ("status_changed", MASKED_CANCEL_REASON) in reasons
    (dispatch_event,) = [e for e in request_events if e["action"] == "dispatched"]
    assert dispatch_event["changes"]["after"]["resource_id"] == str(DIGIT_ID)  # ids untouched
    assert dispatch_event["changes"]["after"]["dispatch_id"] == log["dispatch_id"]
    resource_events = (await client.get(f"{API}/resources/{resource.id}/events")).json()
    (stock_event,) = [e for e in resource_events if e["action"] == "stock_changed"]
    assert stock_event["changes"]["after"]["reason"] == MASKED_STOCK_REASON
    audit = (await client.get(f"{API}/audit")).json()
    audit_reasons = {e["changes"]["after"].get("reason") for e in audit} - {None}
    assert audit_reasons == {MASKED_QUANTITY_REASON, MASKED_CANCEL_REASON, MASKED_STOCK_REASON}

    paths = [f"/requests/{request.id}{p}" for p in ("", "/dispatches", "/events")]
    paths += [f"/resources/{resource.id}{p}" for p in ("/dispatches", "/events")] + ["/audit"]
    paths.append(f"/requests/by-code/{request.reference_code}")
    for path in paths:
        assert_no_digits((await client.get(f"{API}{path}")).text, path)

    # Stored as typed.
    request_id = request.id
    db_session.expire_all()
    stored = await db_session.get(CrisisRequest, request_id)
    assert stored.status_reason == CANCEL_REASON
    assert await db_session.scalar(select(DispatchLog.notes)) == NOTES
    stored_reasons = {
        e.changes["after"].get("reason") for e in await db_session.scalars(select(AuditEvent))
    } - {None}
    assert stored_reasons == {QUANTITY_REASON, CANCEL_REASON, STOCK_REASON}


def test_mask_changes_masks_only_reason_and_notes_and_copies():
    changes = {
        "before": {"status": "new", "reason": None},
        "after": {
            "status": "cancelled",
            "reason": "call 9876543210",
            "notes": "or 9123456789",
            "resource_id": str(DIGIT_ID),
            "duplicate_of": "87654321-4321-4321-8321-210987654321",
            "quantity": 12345678,
            "label": "flat 98765432",
        },
    }
    masked = mask_changes(changes)
    assert masked["after"] == {
        **changes["after"],
        "reason": "call ••••••••10",
        "notes": "or ••••••••89",
    }
    assert masked["before"] == changes["before"]
    assert changes["after"]["reason"] == "call 9876543210"  # the original is untouched
