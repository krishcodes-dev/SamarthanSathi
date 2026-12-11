"""
The lifecycle through the API (gameplan 6.1, 6.2, 6.5): several dispatches per request, status
actions, the dispatch history and the audit trail.
"""

import uuid

import pytest
from sqlalchemy import func, select

from app.core.rate_limit import QUANTITY_PER_MINUTE, STATUS_PER_MINUTE
from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, DispatchLog, RequestStatus
from app.models.user import Role
from tests.conftest import TEST_USER_IDS
from tests.factories import create_request, create_resource

API = "/api/v1"
S = RequestStatus


async def dispatch(client, request_id, resource_id, quantity=None):
    params = {"quantity": quantity} if quantity else {}
    return await client.post(f"{API}/requests/{request_id}/dispatch/{resource_id}", params=params)


async def set_status(client, request_id, **body):
    return await client.post(f"{API}/requests/{request_id}/status", json=body)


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


# ----- the phase exit: NEW to CLOSED through several partial dispatches -----


async def test_new_to_closed_through_partial_dispatches(client, db_session):
    request = await create_request(db_session, quantity=10)
    near = await create_resource(db_session, provider_name="Near", quantity_available=4)
    far = await create_resource(
        db_session, provider_name="Far", latitude=19.2304, longitude=72.8577, quantity_available=50
    )
    # Read the ids now: a refused dispatch rolls back, which expires every loaded object.
    request_id, near_id, far_id = request.id, near.id, far.id

    first = await dispatch(client, request_id, near_id)  # default: the remaining 10; only 4 there
    assert first.status_code == 409
    first = await dispatch(client, request_id, near_id, quantity=4)
    assert first.status_code == 201
    assert first.json()["request_status"] == "in_progress"
    assert (first.json()["fulfilled_quantity"], first.json()["remaining_quantity"]) == (4, 6)

    matches = (await client.get(f"{API}/requests/{request_id}/matches")).json()
    assert (matches["requested_quantity"], matches["fulfilled_quantity"]) == (10, 4)
    assert matches["remaining_quantity"] == 6
    assert [m["provider_name"] for m in matches["matches"]] == ["Far"]  # Near is empty now

    second = await dispatch(client, request_id, far_id)  # default: the remaining 6
    assert second.status_code == 201 and second.json()["quantity_dispatched"] == 6
    assert second.json()["request_status"] == "fulfilled"
    assert second.json()["remaining_quantity"] == 0

    # Fulfilled: no more dispatches or matches, and it has left the default queue.
    assert (await dispatch(client, request_id, far_id, quantity=1)).status_code == 409
    assert (await client.get(f"{API}/requests/{request_id}/matches")).status_code == 409
    queue = (await client.get(f"{API}/requests/queue")).json()
    assert str(request_id) not in [item["id"] for item in queue]
    fulfilled = await client.get(f"{API}/requests/queue", params={"status_filter": "fulfilled"})
    assert [item["id"] for item in fulfilled.json()] == [str(request_id)]

    closed = await set_status(client, request_id, status="closed")
    assert closed.status_code == 200 and closed.json()["status"] == "closed"

    # Sorted here: the whole test is one transaction, so both rows share dispatched_at (now()).
    history = (await client.get(f"{API}/requests/{request_id}/dispatches")).json()
    assert sorted((h["resource_provider"], h["quantity_dispatched"]) for h in history) == [
        ("Far", 6),
        ("Near", 4),
    ]
    assert await logged_total(db_session, request_id) == 10

    trail = await audit_trail(db_session, request_id)
    assert [(a, c["after"].get("status")) for a, c in trail] == [
        ("dispatched", None),
        ("status_changed", "in_progress"),
        ("dispatched", None),
        ("status_changed", "fulfilled"),
        ("status_changed", "closed"),
    ]
    assert trail[0][1] == {
        "before": {"fulfilled_quantity": 0, "resource_stock": 4},
        "after": {
            "fulfilled_quantity": 4,
            "resource_stock": 0,
            "dispatch_id": next(h["dispatch_id"] for h in history if h["quantity_dispatched"] == 4),
            "resource_id": str(near_id),
            "quantity": 4,
        },
    }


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


# ----- status actions -----


async def test_cancel_needs_a_reason_and_records_it(client, db_session):
    request = await create_request(db_session)
    request_id = request.id
    assert (await set_status(client, request_id, status="cancelled")).status_code == 422
    response = await set_status(client, request_id, status="cancelled", reason="  roads clear  ")
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["status_reason"]) == (
        "cancelled",
        "roads clear",
    )
    assert await audit_trail(db_session, request_id) == [
        (
            "status_changed",
            {
                "before": {"status": "new"},
                "after": {"status": "cancelled", "automatic": False, "reason": "roads clear"},
            },
        )
    ]


async def test_duplicate_points_at_another_existing_request(client, db_session):
    original = await create_request(db_session)
    copy = await create_request(db_session)
    original_id, copy_id = original.id, copy.id
    for bad in (None, str(copy_id), str(uuid.uuid4())):
        response = await set_status(client, copy_id, status="duplicate", duplicate_of=bad)
        assert response.status_code == 422
    response = await set_status(client, copy_id, status="duplicate", duplicate_of=str(original_id))
    assert response.status_code == 200
    assert response.json()["duplicate_of"] == str(original_id)
    # Final: nothing more happens to it.
    again = await set_status(client, copy_id, status="cancelled", reason="x")
    assert again.status_code == 409


async def test_duplicates_cant_point_back_at_each_other(client, db_session):
    a_id, b_id = (await create_request(db_session)).id, (await create_request(db_session)).id
    assert (
        await set_status(client, a_id, status="duplicate", duplicate_of=str(b_id))
    ).status_code == 200
    back = await set_status(client, b_id, status="duplicate", duplicate_of=str(a_id))
    assert back.status_code == 422
    assert back.json() == {
        "detail": f"duplicate_of: crisis request {a_id} is a duplicate of {b_id}; "
        "this request is the one it repeats"
    }
    # B stays open, so the message is still in the queue.
    queue = [item["id"] for item in (await client.get(f"{API}/requests/queue")).json()]
    assert str(b_id) in queue


async def test_a_duplicate_of_a_duplicate_names_the_original(client, db_session):
    c_id = (await create_request(db_session)).id
    b_id = (await create_request(db_session, status=S.DUPLICATE, duplicate_of=c_id)).id
    a_id = (await create_request(db_session)).id
    response = await set_status(client, a_id, status="duplicate", duplicate_of=str(b_id))
    assert response.status_code == 422
    assert response.json() == {
        "detail": f"duplicate_of: crisis request {b_id} is a duplicate of {c_id}; "
        f"mark this one as a duplicate of {c_id}"
    }
    assert (
        await set_status(client, a_id, status="duplicate", duplicate_of=str(c_id))
    ).status_code == 200


async def test_a_refused_change_is_409_naming_both_states(client, db_session):
    request = await create_request(db_session, status=S.CLOSED)
    response = await set_status(client, request.id, status="cancelled", reason="too late")
    assert response.status_code == 409
    assert response.json() == {"detail": "Can't change a request from closed to cancelled"}


@pytest.mark.parametrize(("requested", "code"), [(None, 200), (5, 409)])
async def test_fulfilled_by_hand_only_without_a_known_quantity(client, db_session, requested, code):
    request = await create_request(db_session, quantity=requested, status=S.IN_PROGRESS)
    response = await set_status(client, request.id, status="fulfilled")
    assert response.status_code == code


@pytest.mark.parametrize("status", ["new", "in_progress"])
async def test_the_automatic_states_cant_be_set_by_hand(client, db_session, status):
    request = await create_request(db_session)
    assert (await set_status(client, request.id, status=status)).status_code == 409


async def test_status_errors(client, db_session):
    request_id = (await create_request(db_session)).id
    assert (await set_status(client, uuid.uuid4(), status="closed")).status_code == 404
    assert (await set_status(client, request_id, status="bogus")).status_code == 422
    extra = await set_status(client, request_id, status="closed", note="unknown field")
    assert extra.status_code == 422


async def test_status_changes_are_rate_limited(client, db_session):
    request_id = (await create_request(db_session, status=S.CLOSED)).id
    codes = [
        (await set_status(client, request_id, status="closed")).status_code
        for _ in range(STATUS_PER_MINUTE + 1)
    ]
    assert codes == [409] * STATUS_PER_MINUTE + [429]


# ----- history and audit -----


async def test_dispatch_history_of_an_unknown_request_is_404(client):
    assert (await client.get(f"{API}/requests/{uuid.uuid4()}/dispatches")).status_code == 404


async def test_dispatch_history_is_empty_before_any_dispatch(client, db_session):
    request = await create_request(db_session)
    response = await client.get(f"{API}/requests/{request.id}/dispatches")
    assert response.status_code == 200 and response.json() == []


async def test_the_audit_trail_never_holds_the_message_text(client, db_session):
    message = "Contact 9876543210 at Bandra Station, medical emergency, need 2 ambulances"
    body = (await client.post(f"{API}/requests/submit", json={"raw_text": message})).json()
    resource = await create_resource(db_session, quantity_available=10)
    await dispatch(client, body["id"], resource.id, quantity=1)
    await set_status(client, body["id"], status="cancelled", reason="sent elsewhere")
    trail = await audit_trail(db_session, uuid.UUID(body["id"]))
    assert len(trail) == 3
    assert "9876543210" not in str(trail) and "emergency" not in str(trail)


async def test_a_refused_dispatch_writes_no_audit_event(client, db_session):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=1)
    request_id = request.id
    assert (await dispatch(client, request_id, resource.id, quantity=2)).status_code == 409
    assert await audit_trail(db_session, request_id) == []


# ----- quantity correction (6A review, question 2) -----


async def correct(client, request_id, **body):
    return await client.post(f"{API}/requests/{request_id}/quantity", json=body)


async def test_correcting_the_quantity_changes_the_remaining_need(client, db_session):
    request_id = (await create_request(db_session, quantity=3)).id
    response = await correct(client, request_id, requested_quantity=8, reason="caller rang back")
    assert response.status_code == 200
    body = response.json()
    assert (body["requested_quantity"], body["remaining_quantity"], body["status"]) == (8, 8, "new")
    assert await audit_trail(db_session, request_id) == [
        (
            "quantity_corrected",
            {
                "before": {"requested_quantity": 3},
                "after": {"requested_quantity": 8, "reason": "caller rang back"},
            },
        )
    ]


async def test_a_correction_works_when_the_quantity_was_unknown(client, db_session):
    request_id = (await create_request(db_session, quantity=None)).id
    response = await correct(client, request_id, requested_quantity=4)
    assert response.status_code == 200 and response.json()["remaining_quantity"] == 4
    [(_, changes)] = await audit_trail(db_session, request_id)
    assert changes == {"before": {"requested_quantity": None}, "after": {"requested_quantity": 4}}


@pytest.mark.parametrize("lowered_to", [2, 1])  # equal to, and below, what was sent
async def test_lowering_it_to_what_was_sent_fulfils_the_request(client, db_session, lowered_to):
    request_id = (await create_request(db_session, quantity=5)).id
    resource_id = (await create_resource(db_session)).id
    assert (await dispatch(client, request_id, resource_id, 2)).status_code == 201

    response = await correct(client, request_id, requested_quantity=lowered_to)
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["remaining_quantity"]) == ("fulfilled", 0)
    actions = [(a, c["after"].get("status")) for a, c in await audit_trail(db_session, request_id)]
    assert actions[-2:] == [("quantity_corrected", None), ("status_changed", "fulfilled")]
    rows = await db_session.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == request_id).order_by(AuditEvent.id)
    )
    *_, correction, fulfilled_event = rows.all()
    assert fulfilled_event.changes["after"] == {
        "status": "fulfilled",
        "automatic": True,
        "cause": "quantity_correction",
        "cause_event_id": correction.id,
    }


async def test_raising_it_keeps_the_request_in_progress(client, db_session):
    request_id = (await create_request(db_session, quantity=2)).id
    resource_id = (await create_resource(db_session)).id
    await dispatch(client, request_id, resource_id, 1)
    response = await correct(client, request_id, requested_quantity=6)
    assert (response.json()["status"], response.json()["remaining_quantity"]) == ("in_progress", 5)


@pytest.mark.parametrize("status", [S.FULFILLED, S.CLOSED, S.CANCELLED])
async def test_a_finished_request_cant_be_corrected(client, db_session, status):
    request_id = (await create_request(db_session, status=status)).id
    response = await correct(client, request_id, requested_quantity=4)
    assert response.status_code == 409
    assert "new or in-progress" in response.json()["detail"]
    assert await audit_trail(db_session, request_id) == []


@pytest.mark.parametrize(
    "body",
    [
        {"requested_quantity": 0},
        {"requested_quantity": -3},
        {"requested_quantity": 1_000_001},
        {},
        {"requested_quantity": 2, "fulfilled_quantity": 2},
        {"requested_quantity": 2, "reason": " "},
    ],
)
async def test_a_bad_correction_is_422(client, db_session, body):
    request_id = (await create_request(db_session)).id
    assert (await correct(client, request_id, **body)).status_code == 422


async def test_correcting_an_unknown_request_is_404(client):
    assert (await correct(client, uuid.uuid4(), requested_quantity=2)).status_code == 404


async def test_corrections_are_rate_limited(client, db_session):
    request_id = (await create_request(db_session)).id
    codes = [
        (await correct(client, request_id, requested_quantity=2)).status_code
        for _ in range(QUANTITY_PER_MINUTE + 1)
    ]
    assert codes == [200] * QUANTITY_PER_MINUTE + [429]


# ----- the timeline (6C) -----


async def test_events_are_newest_first_and_bounded(client, db_session):
    request_id = (await create_request(db_session, quantity=4)).id
    resource_id = (await create_resource(db_session)).id
    await dispatch(client, request_id, resource_id, 1)
    await correct(client, request_id, requested_quantity=1, reason="only one needed")
    await set_status(client, request_id, status="closed")

    events = (await client.get(f"{API}/requests/{request_id}/events")).json()
    assert [(e["action"], e["changes"]["after"].get("status")) for e in events] == [
        ("status_changed", "closed"),
        ("status_changed", "fulfilled"),
        ("quantity_corrected", None),
        ("status_changed", "in_progress"),
        ("dispatched", None),
    ]
    assert [e["id"] for e in events] == sorted((e["id"] for e in events), reverse=True)
    assert events[2]["changes"] == {
        "before": {"requested_quantity": 4},
        "after": {"requested_quantity": 1, "reason": "only one needed"},
    }
    # Every event names the signed-in dispatcher, the automatic moves included.
    assert {e["actor"] for e in events} == {str(TEST_USER_IDS[Role.DISPATCHER])}
    assert events[0]["occurred_at"]

    newest = (await client.get(f"{API}/requests/{request_id}/events", params={"limit": 2})).json()
    assert newest == events[:2]
    for bad in (0, 501):
        response = await client.get(f"{API}/requests/{request_id}/events", params={"limit": bad})
        assert response.status_code == 422


async def test_events_only_show_that_request(client, db_session):
    a_id, b_id = (await create_request(db_session)).id, (await create_request(db_session)).id
    await correct(client, a_id, requested_quantity=7)
    assert (await client.get(f"{API}/requests/{b_id}/events")).json() == []


async def test_events_of_an_unknown_request_are_404(client):
    assert (await client.get(f"{API}/requests/{uuid.uuid4()}/events")).status_code == 404


# ----- allowed_actions: the server says what a dispatcher may do -----

# What each action sends, as the detail page sends it.
ACTION_CALLS = {
    "correct_quantity": ("quantity", {"requested_quantity": 5}),
    "mark_fulfilled": ("status", {"status": "fulfilled"}),
    "close": ("status", {"status": "closed"}),
    "cancel": ("status", {"status": "cancelled", "reason": "roads clear"}),
    "duplicate": ("status", {"status": "duplicate"}),  # duplicate_of added per call
}


@pytest.mark.parametrize("quantity", [3, None], ids=["known", "unknown"])
@pytest.mark.parametrize("state", list(S), ids=[s.value for s in S])
async def test_allowed_actions_are_exactly_what_the_routes_accept(
    client, db_session, state, quantity
):
    original_id = (await create_request(db_session)).id
    fulfilled = {S.IN_PROGRESS: 1, S.FULFILLED: 3}.get(state, 0)
    extra = {"duplicate_of": original_id} if state is S.DUPLICATE else {}

    async def make() -> uuid.UUID:
        request = await create_request(
            db_session, quantity=quantity, status=state, fulfilled_quantity=fulfilled, **extra
        )
        return request.id

    shown = await client.get(f"{API}/requests/{await make()}")
    allowed = shown.json()["allowed_actions"]
    assert set(allowed) <= set(ACTION_CALLS)

    for action, (route, body) in ACTION_CALLS.items():
        request_id = await make()  # a fresh one each time: an accepted action changes it
        if action == "duplicate":
            body = {**body, "duplicate_of": str(original_id)}
        response = await client.post(f"{API}/requests/{request_id}/{route}", json=body)
        expected = 200 if action in allowed else 409
        assert response.status_code == expected, (action, response.json())


async def test_automatic_moves_name_the_dispatch_that_caused_them(client, db_session):
    request_id = (await create_request(db_session, quantity=2)).id
    resource_id = (await create_resource(db_session)).id
    assert (await dispatch(client, request_id, resource_id, 2)).status_code == 201

    rows = (
        await db_session.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == request_id).order_by(AuditEvent.id)
        )
    ).all()
    assert [e.action for e in rows] == ["dispatched", "status_changed", "status_changed"]
    dispatched, *moves = rows
    assert [(m.changes["after"]["status"], m.changes["after"]["cause"]) for m in moves] == [
        ("in_progress", "dispatch"),
        ("fulfilled", "dispatch"),
    ]
    assert all(m.changes["after"]["cause_event_id"] == dispatched.id for m in moves)
