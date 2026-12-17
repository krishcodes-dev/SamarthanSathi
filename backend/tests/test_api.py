"""
API tests through the real app: the full flow, then the 400/404/409/422 paths. Known bugs assert the
intended behaviour as strict xfails, each naming the Phase 3 step that fixes it.
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.api.routes.requests import MAX_QUEUE_LIMIT, MAX_TOP_N
from app.models.crisis import CrisisRequest, DispatchLog, RequestStatus, Resource, ResourceType
from app.models.feedback import DispatcherFeedback, UserFeedback
from app.services import geocoding, pipeline
from tests.factories import BANDRA, create_request, create_resource

API = "/api/v1"
# Resolves locally (Bandra Station is in the landmark table), so no geocoding call.
MEDICAL_TEXT = "Medical emergency at Bandra Station, need ambulance immediately."
# Two location candidates ("location:" label and NER): used to crash extraction (fixed in 3.3).
TWO_LOCATIONS = (
    "20 families homeless after fire, need 80 blankets and food packets for tonight, "
    "location: Cooper Hospital area"
)


async def stock(db_session, resource_id: uuid.UUID) -> int:
    query = select(Resource.quantity_available).where(Resource.id == resource_id)
    return (await db_session.execute(query)).scalar_one()


async def count(db_session, model, **where) -> int:
    query = select(func.count()).select_from(model).filter_by(**where)
    return (await db_session.execute(query)).scalar_one()


# ----- health and root -----


async def test_root(client):
    response = await client.get("/")
    assert response.status_code == 200 and response.json()["health"] == "/health"


async def test_health_checks_spacy_and_database(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["dependencies"] == {"spacy": "loaded", "database": "connected"}


async def test_v1_health_alias_is_gone(client):
    # Phase 3.7h: the dashboard calls /health, so the /api/v1 alias was removed.
    assert (await client.get(f"{API}/health")).status_code == 404


# ----- the full flow -----


async def test_full_flow_submit_match_dispatch_feedback(client, db_session):
    preview = await client.post(f"{API}/requests/preview", json={"raw_text": MEDICAL_TEXT})
    assert preview.status_code == 200
    assert preview.json()["extraction"]["need_type"] == "medical"
    assert await count(db_session, CrisisRequest) == 0  # preview stores nothing

    submitted = await client.post(f"{API}/requests/submit", json={"raw_text": MEDICAL_TEXT})
    assert submitted.status_code == 201
    body = submitted.json()
    request_id = body["id"]
    assert body["status"] == "new"
    assert body["extraction"]["location"] == "Bandra Station"
    assert body["urgency_analysis"]["level"].startswith("U")

    # Submit copies the indexed columns from the same objects as the JSON (ADR 0003).
    row = await db_session.get(CrisisRequest, uuid.UUID(request_id))
    assert row.need_type == "medical"
    assert row.urgency_score == body["urgency_analysis"]["score"]
    assert row.urgency_level == body["urgency_analysis"]["level"]
    assert (row.latitude, row.longitude) == BANDRA

    fetched = await client.get(f"{API}/requests/{request_id}")
    assert fetched.status_code == 200 and fetched.json()["id"] == request_id

    queue = await client.get(f"{API}/requests/queue")
    assert request_id in [item["id"] for item in queue.json()]

    near = await create_resource(db_session, provider_name="Near", quantity_available=10)
    await create_resource(
        db_session, provider_name="Far", latitude=19.2304, longitude=72.8577, quantity_available=10
    )
    await create_resource(db_session, provider_name="Food", resource_type=ResourceType.FOOD)
    matches = await client.get(f"{API}/requests/{request_id}/matches")
    assert matches.status_code == 200
    assert [m["provider_name"] for m in matches.json()["matches"]] == ["Near", "Far"]

    dispatched = await client.post(
        f"{API}/requests/{request_id}/dispatch/{near.id}", params={"quantity": 4, "notes": "go"}
    )
    assert dispatched.status_code == 201
    assert dispatched.json()["quantity_dispatched"] == 4
    assert await stock(db_session, near.id) == 6
    # One ambulance was asked for; four were sent, so the need is met.
    await db_session.refresh(row)
    assert row.requested_quantity == body["extraction"]["quantity"] == 1
    assert dispatched.json()["request_status"] == "fulfilled"
    assert row.status == RequestStatus.FULFILLED and row.fulfilled_quantity == 4
    assert await count(db_session, DispatchLog, request_id=row.id) == 1

    user_fb = await client.post(
        f"{API}/feedback/user", json={"request_id": request_id, "is_correct": True}
    )
    dispatcher_fb = await client.post(
        f"{API}/feedback/dispatcher",
        json={"request_id": request_id, "extraction_rating": 4, "matching_rating": 5},
    )
    assert user_fb.status_code == dispatcher_fb.status_code == 201
    assert user_fb.json() == dispatcher_fb.json() == {"success": True}
    assert await count(db_session, UserFeedback, request_id=row.id) == 1
    assert await count(db_session, DispatcherFeedback, request_id=row.id) == 1


# ----- queue -----


async def test_queue_orders_by_score_then_oldest_first(client, db_session):
    t0 = datetime.now(UTC)
    low = await create_request(db_session, urgency_score=30, urgency_level="U4 - Low")
    high_new = await create_request(db_session, urgency_score=90, created_at=t0)
    high_old = await create_request(
        db_session, urgency_score=90, created_at=t0 - timedelta(minutes=5)
    )
    ids = [item["id"] for item in (await client.get(f"{API}/requests/queue")).json()]
    assert ids == [str(high_old.id), str(high_new.id), str(low.id)]


async def test_queue_hides_closed_requests_by_default(client, db_session):
    active = await create_request(db_session, status=RequestStatus.IN_PROGRESS)
    fulfilled = await create_request(db_session, status=RequestStatus.FULFILLED)
    ids = [item["id"] for item in (await client.get(f"{API}/requests/queue")).json()]
    assert str(active.id) in ids and str(fulfilled.id) not in ids

    filtered = await client.get(f"{API}/requests/queue", params={"status_filter": "fulfilled"})
    assert [item["id"] for item in filtered.json()] == [str(fulfilled.id)]


async def test_queue_limit(client, db_session):
    for _ in range(3):
        await create_request(db_session)
    assert len((await client.get(f"{API}/requests/queue", params={"limit": 2})).json()) == 2


async def test_queue_rejects_unknown_status(client):
    response = await client.get(f"{API}/requests/queue", params={"status_filter": "bogus"})
    assert response.status_code == 422


async def test_queue_negative_limit_is_422(client):
    assert (await client.get(f"{API}/requests/queue", params={"limit": -1})).status_code == 422


@pytest.mark.parametrize("limit", [0, MAX_QUEUE_LIMIT + 1])
async def test_queue_limit_outside_bounds_is_422(client, limit):
    assert (await client.get(f"{API}/requests/queue", params={"limit": limit})).status_code == 422


async def test_queue_limit_at_the_cap_is_allowed(client):
    response = await client.get(f"{API}/requests/queue", params={"limit": MAX_QUEUE_LIMIT})
    assert response.status_code == 200


# ----- preview and submit -----


async def test_spam_is_rejected_with_400(client):
    text = "Click here to claim your lottery prize now"
    for path in ("preview", "submit"):
        response = await client.post(f"{API}/requests/{path}", json={"raw_text": text})
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail.startswith("Invalid crisis message: ")
        assert "Potential spam content detected" in detail


@pytest.mark.parametrize("raw_text", ["too short", "x" * 5001])
async def test_raw_text_length_is_validated(client, raw_text):
    response = await client.post(f"{API}/requests/submit", json={"raw_text": raw_text})
    assert response.status_code == 422


async def test_preview_with_two_locations_is_200(client):
    response = await client.post(f"{API}/requests/preview", json={"raw_text": TWO_LOCATIONS})
    assert response.status_code == 200


async def test_submit_with_two_locations_is_201(client):
    response = await client.post(f"{API}/requests/submit", json={"raw_text": TWO_LOCATIONS})
    assert response.status_code == 201


async def test_pipeline_runs_off_the_event_loop(client, monkeypatch):
    # spaCy and Nominatim block; they must run in a worker thread, not on the event loop.
    threads = []
    real = pipeline.extract_entities

    def spy(text):
        threads.append(threading.current_thread())
        return real(text)

    monkeypatch.setattr(pipeline, "extract_entities", spy)
    await client.post(f"{API}/requests/preview", json={"raw_text": MEDICAL_TEXT})
    assert threads and threads[0] is not threading.main_thread()


@pytest.mark.parametrize("path", ["preview", "submit"])
async def test_location_is_resolved_once_per_request(client, monkeypatch, path):
    # Every landmark lookup goes through the geocoder's local resolver; count them.
    calls = []
    real = geocoding.fuzzy_resolve_location

    def spy(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(geocoding, "fuzzy_resolve_location", spy)
    await client.post(f"{API}/requests/{path}", json={"raw_text": MEDICAL_TEXT})
    assert len(calls) == 1


# ----- get and matches -----


async def test_unknown_request_is_404(client):
    missing = uuid.uuid4()
    assert (await client.get(f"{API}/requests/{missing}")).status_code == 404
    assert (await client.get(f"{API}/requests/{missing}/matches")).status_code == 404


async def test_malformed_request_id_is_422(client):
    assert (await client.get(f"{API}/requests/not-a-uuid")).status_code == 422


async def test_matches_without_coordinates_is_400(client, db_session):
    request = await create_request(
        db_session, extraction={"need_type": "medical"}, latitude=None, longitude=None
    )
    assert (await client.get(f"{API}/requests/{request.id}/matches")).status_code == 400


async def test_matches_use_the_indexed_columns_not_the_json(client, db_session):
    # The columns say medical at Bandra; the JSON says food somewhere else. Columns win (ADR 0003).
    request = await create_request(
        db_session,
        extraction={"need_type": "food", "latitude": 19.2304, "longitude": 72.8577},
    )
    await create_resource(db_session, provider_name="Bandra Medical")
    await create_resource(db_session, provider_name="Food", resource_type=ResourceType.FOOD)
    response = await client.get(f"{API}/requests/{request.id}/matches")
    matches = response.json()["matches"]
    assert [m["provider_name"] for m in matches] == ["Bandra Medical"]
    assert matches[0]["distance_km"] == 0


async def test_matches_with_no_resources_of_type_is_empty(client, db_session):
    request = await create_request(db_session, need_type="transport")
    response = await client.get(f"{API}/requests/{request.id}/matches")
    assert response.status_code == 200 and response.json()["matches"] == []


async def test_matches_top_n(client, db_session):
    request = await create_request(db_session)
    for i in range(3):
        await create_resource(db_session, provider_name=f"R{i}")
    response = await client.get(f"{API}/requests/{request.id}/matches", params={"top_n": 2})
    assert len(response.json()["matches"]) == 2


async def test_matches_negative_top_n_is_422(client, db_session):
    request = await create_request(db_session)
    await create_resource(db_session)
    response = await client.get(f"{API}/requests/{request.id}/matches", params={"top_n": -1})
    assert response.status_code == 422


@pytest.mark.parametrize("top_n", [0, MAX_TOP_N + 1])
async def test_matches_top_n_outside_bounds_is_422(client, db_session, top_n):
    request = await create_request(db_session)
    response = await client.get(f"{API}/requests/{request.id}/matches", params={"top_n": top_n})
    assert response.status_code == 422


# ----- dispatch -----


async def test_dispatch_defaults_to_the_requested_quantity(client, db_session):
    request = await create_request(db_session, quantity=3)
    resource = await create_resource(db_session, quantity_available=10)
    response = await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    assert response.status_code == 201 and response.json()["quantity_dispatched"] == 3
    assert await stock(db_session, resource.id) == 7


async def test_dispatch_defaults_to_one_without_a_quantity(client, db_session):
    request = await create_request(db_session, quantity=None)
    resource = await create_resource(db_session, quantity_available=10)
    response = await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    assert response.status_code == 201 and response.json()["quantity_dispatched"] == 1


async def test_dispatch_more_than_stock_is_409(client, db_session):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=2)
    # Read the id now: the route's rollback expires every object in the shared session.
    resource_id = resource.id
    response = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource_id}", params={"quantity": 3}
    )
    assert response.status_code == 409
    assert await stock(db_session, resource_id) == 2
    assert await count(db_session, DispatchLog) == 0


async def test_dispatch_exactly_the_stock_succeeds(client, db_session):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=2)
    response = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": 2}
    )
    assert response.status_code == 201
    assert await stock(db_session, resource.id) == 0


async def test_dispatch_for_unknown_request_is_404(client, db_session):
    resource = await create_resource(db_session)
    response = await client.post(f"{API}/requests/{uuid.uuid4()}/dispatch/{resource.id}")
    assert response.status_code == 404


async def test_dispatch_of_unknown_resource_is_404(client, db_session):
    request = await create_request(db_session)
    response = await client.post(f"{API}/requests/{request.id}/dispatch/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["detail"].endswith("not found")
    assert await count(db_session, DispatchLog) == 0


async def test_dispatch_conflict_body_is_a_detail_string(client, db_session):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=1)
    resource_id = resource.id  # the route's rollback expires loaded objects
    response = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource_id}", params={"quantity": 2}
    )
    assert response.status_code == 409
    assert response.json() == {"detail": f"Resource {resource_id} has fewer than 2 units available"}


async def test_dispatch_defaults_to_one_when_extracted_quantity_is_zero(client, db_session):
    request = await create_request(db_session, quantity=0)
    resource = await create_resource(db_session, quantity_available=10)
    response = await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    assert response.status_code == 201 and response.json()["quantity_dispatched"] == 1


@pytest.mark.parametrize("quantity", [0, -5])
async def test_dispatch_non_positive_quantity_is_422(client, db_session, quantity):
    request = await create_request(db_session)
    resource = await create_resource(db_session, quantity_available=10)
    response = await client.post(
        f"{API}/requests/{request.id}/dispatch/{resource.id}", params={"quantity": quantity}
    )
    assert response.status_code == 422
    assert await stock(db_session, resource.id) == 10


# ----- feedback -----


async def test_dispatcher_rating_out_of_range_is_422(client, db_session):
    request = await create_request(db_session)
    response = await client.post(
        f"{API}/feedback/dispatcher", json={"request_id": str(request.id), "matching_rating": 6}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("path", "payload"),
    [("user", {"is_correct": False}), ("dispatcher", {"extraction_rating": 3})],
)
async def test_feedback_for_unknown_request_is_404(client, path, payload):
    response = await client.post(
        f"{API}/feedback/{path}", json={"request_id": str(uuid.uuid4()), **payload}
    )
    assert response.status_code == 404
    assert response.json()["detail"].startswith("Crisis request ")


async def test_feedback_for_unknown_request_stores_nothing(client, db_session):
    await client.post(
        f"{API}/feedback/user", json={"request_id": str(uuid.uuid4()), "is_correct": True}
    )
    assert await count(db_session, UserFeedback) == 0


# ----- dead code -----


async def test_debug_direct_check_route_is_gone(client):
    # 405, not 404: the path still fits GET /requests/{request_id}, so routing answers "method not
    # allowed" and lists GET as the only method. No POST handler exists.
    response = await client.post(f"{API}/requests/direct-check")
    assert response.status_code == 405 and response.headers["allow"] == "GET"
