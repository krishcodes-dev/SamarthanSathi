"""
Providers and resources through the API (gameplan 6.4, ADR 0026): validation and status codes,
derived availability, stock deltas, archive and restore, and their audit events.
"""

import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.api.routes.resources import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT
from app.core.rate_limit import ADMIN_PER_MINUTE, STOCK_PER_MINUTE
from app.models.audit import AuditEvent
from app.models.crisis import DispatchLog, Resource
from app.models.user import Role
from app.utils.geo import MUMBAI_SERVICE_REGION
from tests.factories import create_request, create_resource

API = "/api/v1"


@pytest.fixture
def role() -> Role:
    """Every resource and provider write needs an admin (the reads take a dispatcher too)."""
    return Role.ADMIN


async def trail(db_session, entity_type, entity_id) -> list[tuple[str, dict]]:
    rows = await db_session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == entity_id)
        .order_by(AuditEvent.id)
    )
    return [(e.action, e.changes) for e in rows]


async def new_provider(client, name="Sion Hospital") -> str:
    response = await client.post(f"{API}/providers", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def resource_body(provider_id: str, **overrides) -> dict:
    return {
        "provider_id": provider_id,
        "resource_type": "medical",
        "quantity_available": 5,
        "location_name": "Sion",
        "latitude": 19.0357,
        "longitude": 72.8611,
    } | overrides


async def new_resource(client, **overrides) -> dict:
    provider_id = overrides.pop("provider_id", None) or await new_provider(
        client, f"Provider {uuid.uuid4().hex[:6]}"
    )
    response = await client.post(f"{API}/resources", json=resource_body(provider_id, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


# ----- providers -----


async def test_create_list_and_rename_a_provider(client, db_session):
    provider_id = await new_provider(client, "  Sion Hospital  ")
    listed = (await client.get(f"{API}/providers")).json()
    assert [p["name"] for p in listed if p["id"] == provider_id] == ["Sion Hospital"]

    renamed = await client.patch(f"{API}/providers/{provider_id}", json={"name": "Sion ER"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Sion ER"
    assert await trail(db_session, "provider", uuid.UUID(provider_id)) == [
        ("provider_created", {"before": {}, "after": {"name": "Sion Hospital"}}),
        ("provider_renamed", {"before": {"name": "Sion Hospital"}, "after": {"name": "Sion ER"}}),
    ]


async def test_provider_names_are_unique_ignoring_case(client):
    first = await new_provider(client, "Sion Hospital")
    clash = await client.post(f"{API}/providers", json={"name": "SION hospital"})
    assert clash.status_code == 409 and "ignoring case" in clash.json()["detail"]
    other = await new_provider(client, "KEM Hospital")
    rename = await client.patch(f"{API}/providers/{other}", json={"name": "sion HOSPITAL"})
    assert rename.status_code == 409
    # Changing only the case of its own name is fine.
    same = await client.patch(f"{API}/providers/{first}", json={"name": "SION Hospital"})
    assert same.status_code == 200


@pytest.mark.parametrize(
    "body", [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 256}, {"name": "A", "phone": "123"}]
)
async def test_a_bad_provider_body_is_422(client, body):
    assert (await client.post(f"{API}/providers", json=body)).status_code == 422


async def test_renaming_an_unknown_provider_is_404(client):
    response = await client.patch(f"{API}/providers/{uuid.uuid4()}", json={"name": "X"})
    assert response.status_code == 404


async def test_there_is_no_delete(client):
    provider_id = await new_provider(client)
    resource = await new_resource(client, provider_id=provider_id)
    assert (await client.delete(f"{API}/providers/{provider_id}")).status_code == 405
    assert (await client.delete(f"{API}/resources/{resource['id']}")).status_code == 405


# ----- resources: create, read, list -----


async def test_create_and_get_a_resource(client, db_session):
    provider_id = await new_provider(client, "Sion Hospital")
    created = await new_resource(client, provider_id=provider_id)
    assert created["provider_name"] == "Sion Hospital"
    assert created["availability"] == "available" and created["archived_at"] is None
    fetched = (await client.get(f"{API}/resources/{created['id']}")).json()
    assert fetched == created

    [(action, changes)] = await trail(db_session, "resource", uuid.UUID(created["id"]))
    assert action == "resource_created"
    assert changes["after"] == {
        "provider_id": provider_id,
        "location_name": "Sion",
        "latitude": 19.0357,
        "longitude": 72.8611,
        "resource_type": "medical",
        "quantity_available": 5,
    }


async def test_a_resource_with_no_stock_is_out_of_stock(client):
    created = await new_resource(client, quantity_available=0)
    assert created["availability"] == "out_of_stock"


MIN_LAT, MAX_LAT, MIN_LNG, MAX_LNG = MUMBAI_SERVICE_REGION


@pytest.mark.parametrize(
    "overrides",
    [
        {"latitude": 18.5204, "longitude": 73.8567},  # Pune
        {"latitude": MAX_LAT + 0.01},
        {"longitude": MIN_LNG - 0.01},
        {"quantity_available": -1},
        {"quantity_available": 1_000_001},
        {"resource_type": "spaceship"},
        {"location_name": ""},
        {"availability": "available"},  # derived, never written
        {"archived_at": None},
    ],
)
async def test_a_bad_resource_is_422(client, overrides):
    provider_id = await new_provider(client)
    response = await client.post(f"{API}/resources", json=resource_body(provider_id, **overrides))
    assert response.status_code == 422


async def test_a_resource_needs_a_known_provider(client):
    response = await client.post(f"{API}/resources", json=resource_body(str(uuid.uuid4())))
    assert response.status_code == 422
    assert "provider" in response.json()["detail"]


async def test_the_region_holds_every_seeded_resource():
    from seed_resources import RESOURCES

    assert all(MIN_LAT <= r["latitude"] <= MAX_LAT for r in RESOURCES)
    assert all(MIN_LNG <= r["longitude"] <= MAX_LNG for r in RESOURCES)


async def test_an_unknown_resource_is_404(client):
    missing = uuid.uuid4()
    assert (await client.get(f"{API}/resources/{missing}")).status_code == 404
    for path in ("stock", "archive", "restore"):
        body = {"change": 1, "reason": "x"} if path == "stock" else None
        response = await client.post(f"{API}/resources/{missing}/{path}", json=body)
        assert response.status_code == 404
    assert (await client.patch(f"{API}/resources/{missing}", json={})).status_code == 404


async def test_list_filters_by_type_and_hides_archived_unless_asked(client):
    medical = await new_resource(client)
    food = await new_resource(client, resource_type="food")
    archived = await new_resource(client)
    await client.post(f"{API}/resources/{archived['id']}/archive")

    def ids(response) -> set[str]:
        return {r["id"] for r in response.json()}

    default = ids(await client.get(f"{API}/resources"))
    assert {medical["id"], food["id"]} <= default and archived["id"] not in default
    only_medical = ids(await client.get(f"{API}/resources", params={"resource_type": "medical"}))
    assert medical["id"] in only_medical and food["id"] not in only_medical
    everything = ids(await client.get(f"{API}/resources", params={"include_archived": True}))
    assert archived["id"] in everything


# ----- resources: edit -----


async def test_edit_the_descriptive_fields(client, db_session):
    created = await new_resource(client)
    other = await new_provider(client, "KEM Hospital")
    response = await client.patch(
        f"{API}/resources/{created['id']}",
        json={"provider_id": other, "location_name": "Parel", "latitude": 19.0, "longitude": 72.84},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["provider_name"], body["location_name"], body["latitude"]) == (
        "KEM Hospital",
        "Parel",
        19.0,
    )
    action, changes = (await trail(db_session, "resource", uuid.UUID(created["id"])))[-1]
    assert action == "resource_updated"
    assert changes["before"]["location_name"] == "Sion" and changes["after"]["provider_id"] == other
    assert "resource_type" not in changes["after"]


@pytest.mark.parametrize(
    "body",
    [
        {"resource_type": "food"},  # fixed once created: make a new resource instead
        {"quantity_available": 50},  # stock moves only through /stock
        {"latitude": 19.0},  # half a coordinate
        {"latitude": 28.7, "longitude": 77.1},  # Delhi
        {"archived_at": None},
    ],
)
async def test_a_bad_edit_is_422(client, body):
    created = await new_resource(client)
    response = await client.patch(f"{API}/resources/{created['id']}", json=body)
    assert response.status_code == 422


async def test_editing_to_an_unknown_provider_is_422(client):
    created = await new_resource(client)
    response = await client.patch(
        f"{API}/resources/{created['id']}", json={"provider_id": str(uuid.uuid4())}
    )
    assert response.status_code == 422


# ----- resources: stock -----


async def test_stock_moves_by_signed_changes(client, db_session):
    created = await new_resource(client, quantity_available=5)
    path = f"{API}/resources/{created['id']}/stock"
    added = await client.post(path, json={"change": 7, "reason": "truck arrived"})
    assert added.status_code == 200 and added.json()["quantity_available"] == 12
    removed = await client.post(path, json={"change": -12, "reason": "spoiled"})
    assert removed.json() == removed.json() | {
        "quantity_available": 0,
        "availability": "out_of_stock",
    }

    too_many = await client.post(path, json={"change": -1, "reason": "x"})
    assert too_many.status_code == 409 and "fewer than 0" in too_many.json()["detail"]
    events = await trail(db_session, "resource", uuid.UUID(created["id"]))
    assert [e for e in events if e[0] == "stock_changed"] == [
        (
            "stock_changed",
            {
                "before": {"quantity_available": 5},
                "after": {"quantity_available": 12, "change": 7, "reason": "truck arrived"},
            },
        ),
        (
            "stock_changed",
            {
                "before": {"quantity_available": 12},
                "after": {"quantity_available": 0, "change": -12, "reason": "spoiled"},
            },
        ),
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"change": 0, "reason": "x"},
        {"change": 5},  # a reason is required
        {"change": 5, "reason": "  "},
        {"quantity_available": 5, "reason": "x"},  # never an absolute value
        {"change": 1_000_001, "reason": "x"},
        {"change": 1.5, "reason": "x"},
    ],
)
async def test_a_bad_stock_change_is_422(client, body):
    created = await new_resource(client)
    response = await client.post(f"{API}/resources/{created['id']}/stock", json=body)
    assert response.status_code == 422


# ----- resources: archive and restore -----


async def test_archive_and_restore(client, db_session):
    created = await new_resource(client)
    path = f"{API}/resources/{created['id']}"
    archived = await client.post(f"{path}/archive")
    assert archived.status_code == 200
    assert archived.json()["availability"] == "archived" and archived.json()["archived_at"]
    assert (await client.post(f"{path}/archive")).status_code == 409

    restored = await client.post(f"{path}/restore")
    assert restored.status_code == 200 and restored.json()["availability"] == "available"
    assert (await client.post(f"{path}/restore")).status_code == 409
    actions = [a for a, _ in await trail(db_session, "resource", uuid.UUID(created["id"]))]
    assert actions == ["resource_created", "resource_archived", "resource_restored"]


async def test_archived_and_empty_resources_are_never_matched(client, db_session):
    request = await create_request(db_session, quantity=1)
    live = await create_resource(db_session, provider_name="Live")
    empty = await create_resource(db_session, provider_name="Empty", quantity_available=0)
    archived = await create_resource(db_session, provider_name="Archived")
    assert (await client.post(f"{API}/resources/{archived.id}/archive")).status_code == 200

    matches = (await client.get(f"{API}/requests/{request.id}/matches")).json()["matches"]
    assert [m["provider_name"] for m in matches] == ["Live"]
    assert matches[0]["availability"] == "available"
    assert matches[0]["provider_id"] == str(live.provider_id)
    assert empty.id and archived.id  # both exist, the query skipped them


async def test_dispatch_to_an_archived_resource_is_409(client, db_session):
    # ids up front: a refused route rolls back, which expires the objects this session holds.
    request_id = (await create_request(db_session, quantity=1)).id
    resource_id = (await create_resource(db_session)).id
    dispatch = f"{API}/requests/{request_id}/dispatch/{resource_id}"
    await client.post(f"{API}/resources/{resource_id}/archive")
    response = await client.post(dispatch)
    assert response.status_code == 409 and "archived" in response.json()["detail"]
    await client.post(f"{API}/resources/{resource_id}/restore")
    response = await client.post(dispatch)
    assert response.status_code == 201


async def test_a_resource_with_dispatch_history_cant_be_deleted(client, db_session):
    request = await create_request(db_session, quantity=1)
    resource = await create_resource(db_session)
    assert (
        await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    ).status_code == 201
    with pytest.raises(IntegrityError, match="dispatch_logs_resource_id_fkey"):
        async with db_session.begin_nested():
            await db_session.execute(delete(Resource).where(Resource.id == resource.id))
    logs = await db_session.scalar(
        select(DispatchLog.id).where(DispatchLog.resource_id == resource.id)
    )
    assert logs is not None


async def test_history_names_the_provider(client, db_session):
    request = await create_request(db_session, quantity=2)
    resource = await create_resource(db_session, provider_name="Sion ER")
    await client.post(f"{API}/requests/{request.id}/dispatch/{resource.id}")
    history = (await client.get(f"{API}/requests/{request.id}/dispatches")).json()
    assert [h["resource_provider"] for h in history] == ["Sion ER"]


async def test_admin_writes_are_rate_limited(client):
    responses = [
        (await client.post(f"{API}/providers", json={"name": f"P{i}"})).status_code
        for i in range(ADMIN_PER_MINUTE + 1)
    ]
    assert responses == [201] * ADMIN_PER_MINUTE + [429]


async def test_stock_changes_are_rate_limited(client):
    created = await new_resource(client)
    path = f"{API}/resources/{created['id']}/stock"
    codes = [
        (await client.post(path, json={"change": 1, "reason": "x"})).status_code
        for _ in range(STOCK_PER_MINUTE + 1)
    ]
    assert codes == [200] * STOCK_PER_MINUTE + [429]


# ----- bounded lists (6C) -----


@pytest.mark.parametrize("path", ["resources", "providers"])
async def test_lists_take_a_bounded_limit_in_a_stable_order(client, path):
    for i in range(3):
        await new_resource(client, location_name=f"Spot {i}")
    full = (await client.get(f"{API}/{path}", params={"limit": MAX_LIST_LIMIT})).json()
    two = (await client.get(f"{API}/{path}", params={"limit": 2})).json()
    assert two == full[:2]  # the same order, cut at the limit
    assert (await client.get(f"{API}/{path}")).json() == full[:DEFAULT_LIST_LIMIT]
    for bad in (0, MAX_LIST_LIMIT + 1):
        assert (await client.get(f"{API}/{path}", params={"limit": bad})).status_code == 422


async def test_providers_are_listed_by_name_ignoring_case(client):
    names = [p["name"] for p in (await client.get(f"{API}/providers")).json()]
    assert names == sorted(names, key=str.lower)
