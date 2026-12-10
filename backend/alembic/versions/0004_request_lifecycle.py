"""Request lifecycle: new states, requested and fulfilled quantities, audit events.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10

Gameplan 6.1, 6.2 and 6.5. Autogenerate found the new columns, the foreign key and the audit
table; the rest is by hand:

- request_status_enum: PostgreSQL can't drop an enum value, so a new type is created and the
  column converted with USING: dispatched -> in_progress, resolved -> closed, invalid -> cancelled
  (no code ever set those three). The partial queue index names enum values in its WHERE, so it is
  dropped first and recreated on the new type.
- requested_quantity is backfilled from extraction->'quantity' where that is a positive integer;
  fulfilled_quantity from the sum of each request's dispatch logs.
- The CHECK constraints, which autogenerate doesn't compare.

The downgrade is lossy: fulfilled -> in_progress, closed -> resolved, cancelled and duplicate ->
invalid, and the quantities, reasons, duplicate links and audit events are dropped.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = ("new", "in_progress", "dispatched", "resolved", "invalid")
NEW_STATUSES = ("new", "in_progress", "fulfilled", "closed", "cancelled", "duplicate")
UPGRADE_MAP = {"dispatched": "in_progress", "resolved": "closed", "invalid": "cancelled"}
DOWNGRADE_MAP = {
    "fulfilled": "in_progress",
    "closed": "resolved",
    "cancelled": "invalid",
    "duplicate": "invalid",
}
# Integers that fit in an int4 column and are > 0: at most 9 digits, no leading zero.
POSITIVE_INT = "^[1-9][0-9]{0,8}$"


def _swap_status_type(values: Sequence[str], mapping: dict[str, str]) -> None:
    """Replace request_status_enum by a type with `values`, mapping old values through `mapping`."""
    op.drop_index("ix_crisis_requests_queue_active", table_name="crisis_requests")
    postgresql.ENUM(*values, name="request_status_enum_next").create(op.get_bind())
    cases = " ".join(f"WHEN '{old}' THEN '{new}'" for old, new in mapping.items())
    op.execute(
        "ALTER TABLE crisis_requests ALTER COLUMN status TYPE request_status_enum_next "
        f"USING (CASE status::text {cases} ELSE status::text END)::request_status_enum_next"
    )
    op.execute("DROP TYPE request_status_enum")
    op.execute("ALTER TYPE request_status_enum_next RENAME TO request_status_enum")
    op.create_index(
        "ix_crisis_requests_queue_active",
        "crisis_requests",
        [sa.text("urgency_score DESC"), "created_at"],
        postgresql_where=sa.text("status IN ('new', 'in_progress')"),
    )


def upgrade() -> None:
    _swap_status_type(NEW_STATUSES, UPGRADE_MAP)

    op.add_column(
        "crisis_requests",
        sa.Column(
            "status_reason",
            sa.Text(),
            nullable=True,
            comment="Why a dispatcher set the current status (required to cancel)",
        ),
    )
    op.add_column(
        "crisis_requests",
        sa.Column(
            "duplicate_of",
            sa.UUID(),
            nullable=True,
            comment="The request this one repeats; set exactly when status is duplicate",
        ),
    )
    op.add_column(
        "crisis_requests",
        sa.Column(
            "requested_quantity",
            sa.Integer(),
            nullable=True,
            comment="Units asked for; null when the message gives none",
        ),
    )
    op.add_column(
        "crisis_requests",
        sa.Column(
            "fulfilled_quantity",
            sa.Integer(),
            server_default="0",
            nullable=False,
            comment="Units dispatched so far: the sum of dispatch_logs.dispatched_quantity",
        ),
    )
    op.create_foreign_key(
        "fk_crisis_requests_duplicate_of",
        "crisis_requests",
        "crisis_requests",
        ["duplicate_of"],
        ["id"],
    )

    op.execute(
        "UPDATE crisis_requests SET requested_quantity = (extraction->>'quantity')::int "
        "WHERE jsonb_typeof(extraction->'quantity') = 'number' "
        f"AND extraction->>'quantity' ~ '{POSITIVE_INT}'"
    )
    op.execute(
        "UPDATE crisis_requests r SET fulfilled_quantity = d.total "
        "FROM (SELECT request_id, sum(dispatched_quantity) AS total "
        "      FROM dispatch_logs GROUP BY request_id) d "
        "WHERE d.request_id = r.id"
    )

    op.create_check_constraint(
        "ck_crisis_requests_requested_quantity_positive",
        "crisis_requests",
        "requested_quantity > 0",
    )
    op.create_check_constraint(
        "ck_crisis_requests_fulfilled_quantity_non_negative",
        "crisis_requests",
        "fulfilled_quantity >= 0",
    )
    op.create_check_constraint(
        "ck_crisis_requests_duplicate_of_iff_duplicate",
        "crisis_requests",
        "(status = 'duplicate') = (duplicate_of IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_crisis_requests_not_duplicate_of_itself", "crisis_requests", "duplicate_of <> id"
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "actor",
            sa.String(length=255),
            nullable=True,
            comment="Who did it; null until Phase 7 adds users",
        ),
        sa.Column(
            "action",
            sa.String(length=64),
            nullable=False,
            comment="e.g. dispatched, status_changed",
        ),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="e.g. request"),
        sa.Column("entity_id", sa.UUID(), nullable=False),
        sa.Column(
            "changes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="{before: {...}, after: {...}}: the values that changed",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_events_entity", "audit_events", ["entity_type", "entity_id", "id"])


def downgrade() -> None:
    op.drop_table("audit_events")  # drops its index too
    # Dropping a column drops the constraints on it: the foreign key and the four CHECKs.
    for column in ("fulfilled_quantity", "requested_quantity", "duplicate_of", "status_reason"):
        op.drop_column("crisis_requests", column)
    _swap_status_type(OLD_STATUSES, DOWNGRADE_MAP)
