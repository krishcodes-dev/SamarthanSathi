"""
Migration 0004 on real rows: the status mapping, the quantity backfills, and the lossy downgrade.

It moves the shared test database down to 0003 and back, so it commits real rows on its own
connection, deletes them, and always returns the schema to head.
"""

import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text

from app.core.config import to_psycopg2_url
from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL

# (status at 0003, extraction quantity as JSON, dispatched units) -> expected after 0004
ROWS = {
    "new": ("new", "3", 0),
    "in_progress": ("in_progress", "5", 2),
    "dispatched": ("dispatched", "0", 4),  # quantity 0 means none was found
    "resolved": ("resolved", '"12"', 0),  # a string, not a number: no backfill
    "invalid": ("invalid", "1.5", 0),  # not an integer: no backfill
}
UPGRADED = {
    # key: (status, requested_quantity, fulfilled_quantity)
    "new": ("new", 3, 0),
    "in_progress": ("in_progress", 5, 2),
    "dispatched": ("in_progress", None, 4),
    "resolved": ("closed", None, 0),
    "invalid": ("cancelled", None, 0),
}


@pytest.fixture
def alembic_config() -> Iterator[Config]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    try:
        yield config
    finally:
        command.upgrade(config, "head")  # every later test expects head


def statuses(conn: Connection, ids: dict[str, uuid.UUID]) -> dict[str, str]:
    rows = conn.execute(
        text("SELECT id, status::text FROM crisis_requests WHERE id = ANY(:ids)"),
        {"ids": list(ids.values())},
    )
    by_id = dict(rows.all())
    return {key: by_id[row_id] for key, row_id in ids.items()}


def test_0004_maps_every_old_status_and_backfills_quantities(alembic_config):
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))
    ids = {key: uuid.uuid4() for key in ROWS}
    resource_id = uuid.uuid4()
    command.downgrade(alembic_config, "0003")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO resources (id, resource_type, provider_name, quantity_available, "
                    "latitude, longitude, location_name, availability_status) VALUES "
                    "(:id, 'food', 'Migration test', 100, 19.05, 72.84, 'Bandra', 'available')"
                ),
                {"id": resource_id},
            )
            for key, (status, quantity, dispatched) in ROWS.items():
                conn.execute(
                    text(
                        "INSERT INTO crisis_requests (id, raw_text, urgency_score, urgency_level, "
                        "status, extraction) VALUES (:id, 'migration test', 50, 'U3 - Moderate', "
                        f"'{status}', CAST(:extraction AS jsonb))"
                    ),
                    {"id": ids[key], "extraction": f'{{"quantity": {quantity}}}'},
                )
                # Two logs per dispatched request, so the backfill has to add them up.
                for part in (dispatched // 2, dispatched - dispatched // 2) if dispatched else ():
                    conn.execute(
                        text(
                            "INSERT INTO dispatch_logs (id, request_id, resource_id, "
                            "dispatched_quantity) VALUES (gen_random_uuid(), :r, :res, :q)"
                        ),
                        {"r": ids[key], "res": resource_id, "q": part},
                    )

        command.upgrade(alembic_config, "0004")
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT id, status::text, requested_quantity, fulfilled_quantity "
                    "FROM crisis_requests WHERE id = ANY(:ids)"
                ),
                {"ids": list(ids.values())},
            )
            by_id = {row_id: tuple(rest) for row_id, *rest in rows}
            assert {key: by_id[row_id] for key, row_id in ids.items()} == UPGRADED

        # Rows in the new-only states, then the downgrade maps every state back (lossy).
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE crisis_requests SET status = 'fulfilled' WHERE id = :id"),
                {"id": ids["new"]},
            )
            conn.execute(
                text(
                    "UPDATE crisis_requests SET status = 'duplicate', duplicate_of = :orig "
                    "WHERE id = :id"
                ),
                {"id": ids["in_progress"], "orig": ids["new"]},
            )
        command.downgrade(alembic_config, "0003")
        with engine.connect() as conn:
            assert statuses(conn, ids) == {
                "new": "in_progress",  # was fulfilled
                "in_progress": "invalid",  # was duplicate
                "dispatched": "in_progress",
                "resolved": "resolved",  # closed -> resolved
                "invalid": "invalid",  # cancelled -> invalid
            }
    finally:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM crisis_requests WHERE id = ANY(:ids)"),
                {"ids": list(ids.values())},
            )  # dispatch logs go with them (ON DELETE CASCADE)
            conn.execute(text("DELETE FROM resources WHERE id = :id"), {"id": resource_id})
        engine.dispose()


def test_the_default_queue_still_uses_the_partial_index():
    """The index was dropped and recreated on the new enum type (gameplan 6.1)."""
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))
    try:
        with engine.begin() as conn:
            # On a near-empty table a sequential scan is cheaper; this asks whether the index can
            # serve the query at all, which is what a mismatched predicate or type would break.
            conn.execute(text("SET LOCAL enable_seqscan = off"))
            plan = conn.execute(
                text(
                    "EXPLAIN SELECT id FROM crisis_requests "
                    "WHERE status IN ('new', 'in_progress') "
                    "ORDER BY urgency_score DESC, created_at ASC LIMIT 50"
                )
            ).scalars()
            assert "ix_crisis_requests_queue_active" in "\n".join(plan)
    finally:
        engine.dispose()
