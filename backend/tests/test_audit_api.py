"""
Phase 7C (gameplan 7.5): a resource's history (its dispatches and its own events), the actor's
email on every audit event, and the admins' audit log with readable labels and keyset paging.
"""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, update

from app.models.audit import AuditEvent
from app.models.crisis import DispatchLog
from app.models.user import Role, User
from app.services.audit import UNKNOWN_NEED, UNKNOWN_PLACE, request_label, resource_label
from tests.conftest import TEST_USER_IDS, auth_header
from tests.factories import create_request, create_resource

API = "/api/v1"
ADMIN_EMAIL = "admin@test.example"
PHONE = "9820012345"
RAW_TEXT = f"Need 3 ambulances at Bandra Station, my number is {PHONE}"


@pytest.fixture
def role() -> Role:
    """The audit log is the admins'; the admin also dispatches here (an admin can do it all)."""
    return Role.ADMIN


@pytest.fixture
async def admin_user(db_session) -> User:
    """A real row for the test admin's id, so its events have an actor_email."""
    user = User(
        id=TEST_USER_IDS[Role.ADMIN],
        email=ADMIN_EMAIL,
        password_hash="not-a-hash",  # pragma: allowlist secret
        role=Role.ADMIN,
    )
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
async def clean_audit(db_session) -> None:
    """The log reads every event: start from none (rolled back with the test)."""
    await db_session.execute(delete(AuditEvent))
    await db_session.commit()


async def secret_request(db_session, **overrides):
    """A request whose message text and extracted contact hold a phone number."""
    request = await create_request(db_session, raw_text=RAW_TEXT, **overrides)
    request.extraction = request.extraction | {"location": "Bandra Station", "contact": PHONE}
    await db_session.commit()
    return request


async def dispatch(client, request_id, resource_id, quantity=1):
    response = await client.post(
        f"{API}/requests/{request_id}/dispatch/{resource_id}",
        params={"quantity": quantity, "notes": "Sent from the depot"},
    )
    assert response.status_code == 201, response.text
    return response.json()


# ----- labels -----


def test_labels_read_well_even_when_the_extraction_found_nothing():
    assert request_label("water", "Dadar") == "Water · Dadar"
    assert request_label(None, None) == f"{UNKNOWN_NEED} · {UNKNOWN_PLACE}"
    assert resource_label("Sion Hospital", "Sion") == "Sion Hospital · Sion"


# ----- a resource's dispatches and events -----


async def test_a_resources_dispatches_newest_first_with_the_request_they_went_to(
    client, db_session
):
    resource = await create_resource(db_session, provider_name="Lilavati", quantity_available=10)
    first = await secret_request(db_session)
    second = await create_request(db_session, need_type="medical")
    await dispatch(client, first.id, resource.id, 2)
    # The test's one transaction gives every dispatch the same now(); in production each commits
    # on its own. Move the first back a minute, as its own earlier transaction would have.
    await db_session.execute(
        update(DispatchLog)
        .where(DispatchLog.request_id == first.id)
        .values(dispatched_at=DispatchLog.dispatched_at - timedelta(minutes=1))
    )
    await db_session.commit()
    await dispatch(client, second.id, resource.id, 1)

    response = await client.get(f"{API}/resources/{resource.id}/dispatches")
    assert response.status_code == 200
    items = response.json()
    assert [i["request_id"] for i in items] == [str(second.id), str(first.id)]
    assert items[1]["request_label"] == "Medical · Bandra Station"
    assert items[1]["quantity_dispatched"] == 2
    assert items[1]["notes"] == "Sent from the depot"
    assert items[0]["request_label"] == f"Medical · {UNKNOWN_PLACE}"

    limited = await client.get(f"{API}/resources/{resource.id}/dispatches", params={"limit": 1})
    assert [i["request_id"] for i in limited.json()] == [str(second.id)]


async def test_a_resources_events_newest_first_with_the_actor(client, db_session, admin_user):
    resource = await create_resource(db_session)
    for change in (5, -2):
        stock = await client.post(
            f"{API}/resources/{resource.id}/stock", json={"change": change, "reason": "Recount"}
        )
        assert stock.status_code == 200
    assert (await client.post(f"{API}/resources/{resource.id}/archive")).status_code == 200

    # Archived resources keep their history.
    response = await client.get(f"{API}/resources/{resource.id}/events")
    assert response.status_code == 200
    events = response.json()
    assert [e["action"] for e in events] == ["resource_archived", "stock_changed", "stock_changed"]
    assert events[1]["changes"]["after"] == {
        "quantity_available": 13,
        "change": -2,
        "reason": "Recount",
    }
    assert {e["actor_email"] for e in events} == {ADMIN_EMAIL}
    assert (await client.get(f"{API}/resources/{resource.id}/dispatches")).json() == []


@pytest.mark.parametrize("route", ["dispatches", "events"])
async def test_an_unknown_resource_is_404(client, route):
    response = await client.get(f"{API}/resources/{uuid.uuid4()}/{route}")
    assert response.status_code == 404


async def test_a_dispatcher_reads_a_resources_history(anon_client, db_session):
    resource = await create_resource(db_session)
    headers = auth_header(Role.DISPATCHER)
    for route in ("dispatches", "events"):
        response = await anon_client.get(f"{API}/resources/{resource.id}/{route}", headers=headers)
        assert response.status_code == 200


# ----- actor_email -----


async def test_request_events_name_the_actor_by_email(client, anon_client, db_session, admin_user):
    resource = await create_resource(db_session)
    request = await create_request(db_session)
    await dispatch(client, request.id, resource.id)
    # The same action by a signed-in user that no longer exists: no email.
    gone = auth_header(Role.ADMIN, user_id=uuid.uuid4())
    cancel = await anon_client.post(
        f"{API}/requests/{request.id}/status",
        json={"status": "cancelled", "reason": "Test"},
        headers=gone,
    )
    assert cancel.status_code == 200, cancel.text

    events = (await client.get(f"{API}/requests/{request.id}/events")).json()
    assert [(e["action"], e["actor_email"]) for e in events] == [
        ("status_changed", None),  # the user that is gone
        ("status_changed", ADMIN_EMAIL),  # automatic: in progress after the dispatch
        ("dispatched", ADMIN_EMAIL),
    ]


# ----- the audit log -----


async def test_the_log_is_admin_only(anon_client):
    dispatcher = await anon_client.get(f"{API}/audit", headers=auth_header(Role.DISPATCHER))
    assert dispatcher.status_code == 403
    assert (await anon_client.get(f"{API}/audit")).status_code == 401


async def test_the_log_labels_every_kind_of_subject(client, db_session, admin_user, clean_audit):
    provider = (await client.post(f"{API}/providers", json={"name": "Nair Hospital"})).json()
    resource = (
        await client.post(
            f"{API}/resources",
            json={
                "provider_id": provider["id"],
                "resource_type": "medical",
                "quantity_available": 5,
                "location_name": "Mumbai Central",
                "latitude": 18.97,
                "longitude": 72.82,
            },
        )
    ).json()
    request = await secret_request(db_session)
    await dispatch(client, request.id, resource["id"])
    nameless = await create_request(db_session, need_type=None)
    cancel = await client.post(
        f"{API}/requests/{nameless.id}/status", json={"status": "cancelled", "reason": "Test"}
    )
    assert cancel.status_code == 200, cancel.text

    log = (await client.get(f"{API}/audit")).json()
    by_action = {(e["entity_type"], e["action"]): e for e in log}
    created = by_action[("provider", "provider_created")]
    assert created["entity_label"] == "Nair Hospital"
    assert created["entity_id"] == provider["id"]
    assert created["actor_email"] == ADMIN_EMAIL
    assert by_action[("resource", "resource_created")]["entity_label"] == (
        "Nair Hospital · Mumbai Central"
    )
    dispatched = by_action[("request", "dispatched")]
    assert dispatched["entity_label"] == "Medical · Bandra Station"
    assert dispatched["resource_label"] == "Nair Hospital · Mumbai Central"
    cancelled = next(e for e in log if e["entity_id"] == str(nameless.id))
    assert cancelled["entity_label"] == f"{UNKNOWN_NEED} · {UNKNOWN_PLACE}"
    assert cancelled["resource_label"] is None


async def test_no_message_text_or_contact_in_any_audit_or_dispatch_answer(client, db_session):
    resource = await create_resource(db_session)
    request = await secret_request(db_session)
    await dispatch(client, request.id, resource.id)
    answers = [
        await client.get(f"{API}/audit"),
        await client.get(f"{API}/requests/{request.id}/events"),
        await client.get(f"{API}/resources/{resource.id}/dispatches"),
        await client.get(f"{API}/resources/{resource.id}/events"),
    ]
    for answer in answers:
        assert answer.status_code == 200
        assert PHONE not in answer.text
        assert "my number is" not in answer.text


async def test_newest_first_and_paging_with_before_id_has_no_gaps_or_repeats(
    client, db_session, clean_audit
):
    resource = await create_resource(db_session, quantity_available=100)
    for n in range(7):
        stock = await client.post(
            f"{API}/resources/{resource.id}/stock", json={"change": 1, "reason": f"Count {n}"}
        )
        assert stock.status_code == 200
    every = [e["id"] for e in (await client.get(f"{API}/audit")).json()]
    assert len(every) == 7
    assert every == sorted(every, reverse=True)

    pages, before = [], None
    while True:
        params = {"limit": 3} | ({"before_id": before} if before else {})
        page = [e["id"] for e in (await client.get(f"{API}/audit", params=params)).json()]
        if not page:
            break
        pages.append(page)
        before = page[-1]
    assert [len(p) for p in pages] == [3, 3, 1]
    assert [i for p in pages for i in p] == every


async def test_the_type_filter(client, db_session, clean_audit):
    resource = await create_resource(db_session)
    request = await create_request(db_session)
    await dispatch(client, request.id, resource.id)
    assert (await client.post(f"{API}/providers", json={"name": "KEM"})).status_code == 201

    for entity_type, actions in {
        "request": {"dispatched", "status_changed"},
        "provider": {"provider_created"},
        "resource": set(),  # a dispatch is the request's event
    }.items():
        log = (await client.get(f"{API}/audit", params={"entity_type": entity_type})).json()
        assert {e["action"] for e in log} == actions
        assert {e["entity_type"] for e in log} <= {entity_type}
    assert (await client.get(f"{API}/audit", params={"entity_type": "user"})).status_code == 422
