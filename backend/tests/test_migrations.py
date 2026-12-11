"""
Migrations on real rows: 0004 (status mapping, quantity backfills, lossy downgrade) and 0005
(providers from names, dropped availability, the downgrade restoring provider names).

It moves the shared test database down to 0003 and back, so it commits real rows on its own
connection, deletes them, and always returns the schema to head.
"""

import re
import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import to_psycopg2_url
from app.models.crisis import REFERENCE_CODE_PATTERN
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


# ----- 0005: providers, derived availability, archive -----

# (provider_name, quantity, availability_status at 0004)
RESOURCES_0004 = {
    "a": ("Sion Hospital", 5, "available"),
    "b": ("SION hospital", 0, "partially_available"),  # the same provider, other case, empty
    "c": ("KEM Hospital", 3, "unavailable"),  # stock but marked unavailable: available after 0005
}


def test_0005_makes_providers_and_restores_provider_names(alembic_config):
    from seed_resources import provider_seed_id

    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))
    ids = {key: uuid.uuid4() for key in RESOURCES_0004}
    request_id = uuid.uuid4()
    command.downgrade(alembic_config, "0004")
    try:
        with engine.begin() as conn:
            for key, (name, quantity, availability) in RESOURCES_0004.items():
                conn.execute(
                    text(
                        "INSERT INTO resources (id, resource_type, provider_name, "
                        "quantity_available, latitude, longitude, location_name, "
                        "availability_status) VALUES (:id, 'food', :name, :q, 19.05, 72.84, "
                        "'Bandra', CAST(:a AS availability_status_enum))"
                    ),
                    {"id": ids[key], "name": name, "q": quantity, "a": availability},
                )

        command.upgrade(alembic_config, "0005")
        with engine.begin() as conn:
            providers = dict(
                conn.execute(
                    text(
                        "SELECT r.id, p.id FROM resources r JOIN providers p "
                        "ON p.id = r.provider_id WHERE r.id = ANY(:ids)"
                    ),
                    {"ids": list(ids.values())},
                ).all()
            )
            names = dict(
                conn.execute(
                    text("SELECT id, name FROM providers WHERE id = ANY(:ids)"),
                    {"ids": list(set(providers.values()))},
                ).all()
            )
            # One provider per name ignoring case, with the seed's deterministic ids.
            sion, kem = provider_seed_id("Sion Hospital"), provider_seed_id("KEM Hospital")
            assert {key: providers[ids[key]] for key in ids} == {"a": sion, "b": sion, "c": kem}
            assert names == {
                sion: "SION hospital",
                kem: "KEM Hospital",
            }  # byte order: "SION" < "Sion"
            columns = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'resources'"
                )
            ).scalars()
            assert {"provider_name", "availability_status"}.isdisjoint(columns)
            assert (
                conn.execute(
                    text("SELECT count(*) FROM pg_type WHERE typname = 'availability_status_enum'")
                ).scalar()
                == 0
            )

            # Archive one and log a dispatch, for the downgrade to map back.
            conn.execute(
                text("UPDATE resources SET archived_at = now() WHERE id = :id"), {"id": ids["c"]}
            )
            conn.execute(
                text(
                    "INSERT INTO crisis_requests (id, raw_text, urgency_score, urgency_level, "
                    "status) VALUES (:id, 'migration test', 50, 'U3 - Moderate', 'new')"
                ),
                {"id": request_id},
            )
            conn.execute(
                text(
                    "INSERT INTO dispatch_logs (id, request_id, resource_id, dispatched_quantity) "
                    "VALUES (gen_random_uuid(), :r, :res, 1)"
                ),
                {"r": request_id, "res": ids["a"]},
            )

        command.downgrade(alembic_config, "0004")
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT id, provider_name, availability_status::text FROM resources "
                    "WHERE id = ANY(:ids)"
                ),
                {"ids": list(ids.values())},
            )
            by_id = {row_id: tuple(rest) for row_id, *rest in rows}
            assert {key: by_id[row_id] for key, row_id in ids.items()} == {
                "a": ("SION hospital", "available"),  # the provider's name, from the join
                "b": ("SION hospital", "unavailable"),  # no stock
                "c": ("KEM Hospital", "unavailable"),  # archived
            }
            assert conn.execute(text("SELECT to_regclass('providers')")).scalar() is None
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM crisis_requests WHERE id = :id"), {"id": request_id})
            conn.execute(
                text("DELETE FROM resources WHERE id = ANY(:ids)"), {"ids": list(ids.values())}
            )
        engine.dispose()


def test_matching_uses_the_matchable_index():
    """The matches query (one type, not archived, in stock) can be served by
    ix_resources_matchable, with the type as its index condition.

    On a fresh test database the table is empty and has no statistics, so this index and
    ix_resources_resource_type cost the same and the planner may take either: a tie, not a
    preference. So the other one is set aside here, in a transaction that is rolled back."""
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            conn.execute(text("SET LOCAL enable_seqscan = off"))
            conn.execute(text("DROP INDEX ix_resources_resource_type"))
            plan = conn.execute(
                text(
                    "EXPLAIN SELECT * FROM resources WHERE resource_type = 'medical' "
                    "AND archived_at IS NULL AND quantity_available > 0"
                )
            ).scalars()
            plan = "\n".join(plan)
            assert "ix_resources_matchable" in plan
            assert "Index Cond: ((resource_type = 'medical'::resource_type_enum) AND " in plan
            transaction.rollback()  # the index stays
    finally:
        engine.dispose()


def test_0007_adds_and_drops_the_audit_type_index(alembic_config):
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))

    def indexes() -> set[str]:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'audit_events'")
            )
            return set(rows.scalars())

    try:
        assert "ix_audit_events_type_id" in indexes()
        command.downgrade(alembic_config, "0006")
        assert "ix_audit_events_type_id" not in indexes()
        assert "ix_audit_events_entity" in indexes()
        command.upgrade(alembic_config, "0007")
        assert "ix_audit_events_type_id" in indexes()
    finally:
        engine.dispose()


# ----- 0008: channels, reference codes, inbound messages -----


def test_0008_backfills_channel_and_codes_and_round_trips(alembic_config):
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))
    ids = [uuid.uuid4() for _ in range(3)]

    def has(conn: Connection, sql: str) -> bool:
        return conn.execute(text(sql)).scalar() is not None

    command.downgrade(alembic_config, "0007")
    try:
        with engine.begin() as conn:
            for row_id in ids:
                conn.execute(
                    text(
                        "INSERT INTO crisis_requests (id, raw_text, urgency_score, urgency_level, "
                        "status) VALUES (:id, 'migration test', 50, 'U3 - Moderate', 'new')"
                    ),
                    {"id": row_id},
                )

        command.upgrade(alembic_config, "0008")
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT channel::text, reference_code FROM crisis_requests WHERE id = ANY(:ids)"
                ),
                {"ids": ids},
            ).all()
            assert {channel for channel, _ in rows} == {"web"}
            codes = [code for _, code in rows]
            assert len(set(codes)) == 3
            assert all(re.fullmatch(REFERENCE_CODE_PATTERN, code) for code in codes)
            # The CHECK refuses a malformed code; the unique constraint a repeated one.
            for bad in ("abcd-efgh", codes[1]):
                with pytest.raises(IntegrityError):
                    with conn.begin_nested():
                        conn.execute(
                            text("UPDATE crisis_requests SET reference_code = :c WHERE id = :id"),
                            {"c": bad, "id": ids[0]},
                        )
            assert has(conn, "SELECT to_regclass('inbound_messages')")

        command.downgrade(alembic_config, "0007")
        with engine.connect() as conn:
            columns = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'crisis_requests'"
                )
            ).scalars()
            assert {"channel", "reference_code"}.isdisjoint(columns)
            assert not has(conn, "SELECT to_regclass('inbound_messages')")
            assert not has(conn, "SELECT 1 FROM pg_type WHERE typname = 'channel_enum'")
    finally:
        command.upgrade(alembic_config, "head")
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM crisis_requests WHERE id = ANY(:ids)"), {"ids": ids})
        engine.dispose()


def test_0009_adds_the_outbox_and_round_trips(alembic_config):
    engine = create_engine(to_psycopg2_url(TEST_DATABASE_URL))

    def has(conn: Connection, sql: str) -> bool:
        return conn.execute(text(sql)).scalar() is not None

    try:
        with engine.begin() as conn:
            assert has(conn, "SELECT to_regclass('outbound_messages')")
            conn.execute(
                text(
                    "INSERT INTO outbound_messages (key, channel, recipient, kind, text) "
                    "VALUES ('migration-test', 'telegram', '1', 'reply', 'hi')"
                )
            )
            row = conn.execute(
                text(
                    "SELECT state::text, attempts, next_attempt_at <= now() "
                    "FROM outbound_messages WHERE key = 'migration-test'"
                )
            ).one()
            assert tuple(row) == ("pending", 0, True)
            # The unique key refuses a second row with the same key.
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO outbound_messages (key, channel, recipient, kind, text) "
                            "VALUES ('migration-test', 'telegram', '1', 'reply', 'again')"
                        )
                    )
            conn.execute(text("DELETE FROM outbound_messages WHERE key = 'migration-test'"))

        command.downgrade(alembic_config, "0008")
        with engine.connect() as conn:
            assert not has(conn, "SELECT to_regclass('outbound_messages')")
            for enum in ("message_kind_enum", "message_state_enum"):
                assert not has(conn, f"SELECT 1 FROM pg_type WHERE typname = '{enum}'")
            assert has(conn, "SELECT 1 FROM pg_type WHERE typname = 'channel_enum'")  # 0008's
    finally:
        command.upgrade(alembic_config, "head")
        engine.dispose()
