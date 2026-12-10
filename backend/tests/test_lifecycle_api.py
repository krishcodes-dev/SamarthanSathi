"""
The lifecycle through the API (gameplan 6.1, 6.2, 6.5): several dispatches per request, the
quantities and the audit trail.
"""

import uuid

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, DispatchLog, RequestStatus
from tests.factories import create_request, create_resource

API = "/api/v1"
S = RequestStatus


async def dispatch(client, request_id, resource_id, quantity=None):
    params = {"quantity": quantity} if quantity else {}
    return await client.post(f"{API}/requests/{request_id}/dispatch/{resource_id}", params=params)


async def audit_trail(db_session, request_id) -> list[tuple[str, dict]]:
    rows = await db_session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "request", AuditEvent.entity_id == request_id)
        .order_by(AuditEvent.id)
    )
    return [(e.action, e.changes) for e in rows]


async def logged_total(db_session, request_id) -> int:
    query = select(func.coalesce(func.sum(DispatchLog.dispatched_quantity), 0)).where(
        DispatchLog.request_id == request_id
    )
    return await db_session.scalar(query)


# ----- quantities -----


async def test_submit_stores_the_requested_quantity(client, db_session):
    text = "Need 40 food packets at Bandra Station urgently"
    body = (await client.post(f"{API}/requests/submit", json={"raw_text": text})).json()
    row = await db_session.get(CrisisRequest, uuid.UUID(body["id"]))
    assert row.requested_quantity == body["extraction"]["quantity"] == 40
    assert (body["requested_quantity"], body["fulfilled_quantity"]) == (40, 0)
    assert body["remaining_quantity"] == 40


async def test_an_explicit_quantity_may_exceed_the_remaining_need(client, db_session):
    request = await create_request(db_session, quantity=2)
    resource = await create_resource(db_session, quantity_available=10)
    response = await dispatch(client, request.id, resource.id, quantity=5)
    assert response.status_code == 201
    body = response.json()
    assert (body["fulfilled_quantity"], body["remaining_quantity"]) == (5, 0)
    assert body["request_status"] == "fulfilled"


async def test_unknown_quantity_dispatches_one_and_stays_in_progress(client, db_session):
    request = await create_request(db_session, quantity=None)
    resource = await create_resource(db_session, quantity_available=10)
    for _ in range(2):
        response = await dispatch(client, request.id, resource.id)
        assert response.json()["quantity_dispatched"] == 1
    body = response.json()
    assert body["request_status"] == "in_progress"
    assert (body["requested_quantity"], body["remaining_quantity"]) == (None, None)
    assert body["fulfilled_quantity"] == 2


async def test_matches_score_against_the_remaining_need(client, db_session):
    request = await create_request(db_session, quantity=10, status=S.IN_PROGRESS)
    request.fulfilled_quantity = 7
    await db_session.commit()
    await create_resource(db_session, quantity_available=3)
    match = (await client.get(f"{API}/requests/{request.id}/matches")).json()["matches"][0]
    # 3 in stock covers the remaining 3 fully; against the original 10 it would be partial.
    assert (match["is_partial_fulfillment"], match["fulfillment_ratio"]) == (False, 1.0)


async def test_queue_items_carry_quantities_from_the_columns(client, db_session):
    # The JSON says quantity 99 and need food; the columns say 10 and medical. Columns win.
    request = await create_request(
        db_session,
        quantity=10,
        status=S.IN_PROGRESS,
        extraction={"need_type": "food", "quantity": 99},
    )
    request.fulfilled_quantity = 4
    await db_session.commit()
    [item] = (await client.get(f"{API}/requests/queue")).json()
    assert item["id"] == str(request.id)
    assert (item["requested_quantity"], item["fulfilled_quantity"]) == (10, 4)
    assert (item["remaining_quantity"], item["need_type"]) == (6, "medical")
    assert (item["urgency_score"], item["urgency_level"]) == (70, "U2 - High")


@pytest.mark.parametrize("status", [S.FULFILLED, S.CLOSED, S.CANCELLED])
async def test_dispatch_and_matches_need_an_open_request(client, db_session, status):
    request = await create_request(db_session, status=status)
    resource = await create_resource(db_session, quantity_available=10)
    request_id, resource_id = request.id, resource.id  # the route's rollback expires them
    response = await dispatch(client, request_id, resource_id, quantity=1)
    assert response.status_code == 409
    assert response.json() == {
        "detail": f"Request {request_id} is {status.value}: dispatch needs a new or in-progress "
        "request"
    }
    assert (await client.get(f"{API}/requests/{request_id}/matches")).status_code == 409
    assert await logged_total(db_session, request_id) == 0


async def test_fulfilled_always_equals_the_sum_of_the_dispatch_logs(client, db_session):
    request = await create_request(db_session, quantity=20)
    small = await create_resource(db_session, quantity_available=3)
    big = await create_resource(db_session, quantity_available=30)
    request_id = request.id
    for resource_id, quantity in [(small.id, 2), (small.id, 2), (big.id, 5), (big.id, 1)]:
        await dispatch(client, request_id, resource_id, quantity)  # the second one is a 409
        row = await db_session.get(CrisisRequest, request_id, populate_existing=True)
        assert row.fulfilled_quantity == await logged_total(db_session, request_id)
    assert row.fulfilled_quantity == 8


async def test_a_refused_dispatch_writes_no_audit_event(client, db_session):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=1)
    request_id = request.id
    assert (await dispatch(client, request_id, resource.id, quantity=2)).status_code == 409
    assert await audit_trail(db_session, request_id) == []
