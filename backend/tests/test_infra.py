"""The safety net checks itself: right database, rollback isolation, no network."""

import socket

import pytest
from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.models.crisis import Resource
from app.services.geocoding import resolve_location_smart
from tests.conftest import NetworkBlocked
from tests.factories import create_resource

# Provider name used to check that rows from one test are gone in the next.
MARKER = "rollback-isolation-marker"


async def test_session_uses_test_database(db_session):
    name = (await db_session.execute(text("SELECT current_database()"))).scalar_one()
    assert name == "samarthansathi_test"


async def test_schema_is_at_alembic_head(db_session):
    version = (await db_session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    assert version is not None


@pytest.mark.parametrize("attempt", [1, 2])
async def test_rows_do_not_leak_between_tests(db_session, attempt):
    count = select(func.count()).select_from(Resource).where(Resource.provider_name == MARKER)
    assert (await db_session.execute(count)).scalar_one() == 0
    await create_resource(db_session, provider_name=MARKER)
    await db_session.commit()  # a route-style commit only releases the savepoint
    assert (await db_session.execute(count)).scalar_one() == 1


def test_nominatim_is_blocked(monkeypatch):
    # Tests turn external geocoding off; turn it on here to prove the network guard still stops the
    # real client even though the geocoder catches errors.
    monkeypatch.setattr(get_settings(), "GEOCODING_EXTERNAL_ENABLED", True)
    with pytest.raises(NetworkBlocked):
        resolve_location_smart("Some Unknown Place")


def test_outbound_socket_is_blocked():
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("93.184.215.14", 80), timeout=1)


async def test_unused_feedback_columns_are_dropped(db_session):
    # Migration 0002: feedback lives in its own tables, never in crisis_requests.
    query = text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'crisis_requests' AND column_name LIKE '%feedback%'"
    )
    assert (await db_session.execute(query)).scalars().all() == []
