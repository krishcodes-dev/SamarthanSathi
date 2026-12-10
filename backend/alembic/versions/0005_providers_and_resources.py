"""Providers, derived availability, archived resources, dispatch history that can't vanish.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10

Gameplan 6.4 (ADR 0026). Autogenerate found the table, columns, indexes and foreign keys; the rest
is by hand:

- One provider per distinct resources.provider_name. Names equal ignoring case become one,
  keeping the first spelling in byte order (COLLATE "C", so the locale doesn't decide). Ids are
  uuid5(PROVIDER_NAMESPACE, "provider:" + lower(name)), the same ids seed_resources.py gives
  (ADR 0013), so a later seed updates these rows instead of colliding on the unique name.
- resources.provider_id is filled from the join, then made NOT NULL; provider_name is dropped.
- availability_status and its enum type are dropped: availability is derived from archived_at and
  stock. ix_resources_type_availability gives way to ix_resources_matchable, a partial index for
  the matching query.
- dispatch_logs.resource_id becomes ON DELETE RESTRICT.

The downgrade restores provider_name from the join and availability_status as 'unavailable' for an
archived or empty resource, else 'available'; archived_at and the providers table are lost.
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# seed_resources.SEED_NAMESPACE, copied: a migration must not import app code that may change.
PROVIDER_NAMESPACE = uuid.UUID("5f0c3f4e-9a57-4d0e-8a43-3b0d6a9c2e11")
OLD_AVAILABILITY = ("available", "partially_available", "unavailable", "dispatched")


def provider_id(name: str) -> uuid.UUID:
    return uuid.uuid5(PROVIDER_NAMESPACE, "provider:" + name.lower())


def upgrade() -> None:
    op.create_table(
        "providers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_providers_name_lower", "providers", [sa.text("lower(name)")], unique=True)

    conn = op.get_bind()
    names = conn.execute(
        sa.text(
            'SELECT min(provider_name COLLATE "C") FROM resources GROUP BY lower(provider_name)'
        )
    ).scalars()
    rows = [{"id": provider_id(name), "name": name} for name in names]
    if rows:
        conn.execute(sa.text("INSERT INTO providers (id, name) VALUES (:id, :name)"), rows)

    op.add_column("resources", sa.Column("provider_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE resources r SET provider_id = p.id FROM providers p "
        "WHERE lower(p.name) = lower(r.provider_name)"
    )
    op.alter_column("resources", "provider_id", nullable=False)
    op.create_index(op.f("ix_resources_provider_id"), "resources", ["provider_id"], unique=False)
    op.create_foreign_key(
        "fk_resources_provider_id", "resources", "providers", ["provider_id"], ["id"]
    )
    op.drop_column("resources", "provider_name")

    op.add_column("resources", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_index("ix_resources_availability_status", table_name="resources")
    op.drop_index("ix_resources_type_availability", table_name="resources")
    op.drop_column("resources", "availability_status")
    postgresql.ENUM(name="availability_status_enum").drop(op.get_bind())
    op.create_index(
        "ix_resources_matchable",
        "resources",
        ["resource_type", "quantity_available"],
        unique=False,
        postgresql_where=sa.text("archived_at IS NULL"),
    )

    op.drop_constraint("dispatch_logs_resource_id_fkey", "dispatch_logs", type_="foreignkey")
    op.create_foreign_key(
        "dispatch_logs_resource_id_fkey",
        "dispatch_logs",
        "resources",
        ["resource_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("dispatch_logs_resource_id_fkey", "dispatch_logs", type_="foreignkey")
    op.create_foreign_key(
        "dispatch_logs_resource_id_fkey",
        "dispatch_logs",
        "resources",
        ["resource_id"],
        ["id"],
        ondelete="CASCADE",
    )

    availability_enum = postgresql.ENUM(*OLD_AVAILABILITY, name="availability_status_enum")
    availability_enum.create(op.get_bind())
    op.add_column(
        "resources",
        sa.Column("availability_status", availability_enum, nullable=True),
    )
    op.execute(
        "UPDATE resources SET availability_status = CASE "
        "WHEN archived_at IS NOT NULL OR quantity_available <= 0 "
        "THEN 'unavailable'::availability_status_enum "
        "ELSE 'available'::availability_status_enum END"
    )
    op.alter_column("resources", "availability_status", nullable=False)
    op.drop_index(
        "ix_resources_matchable",
        table_name="resources",
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.create_index(
        "ix_resources_type_availability",
        "resources",
        ["resource_type", "availability_status"],
        unique=False,
    )
    op.create_index(
        "ix_resources_availability_status", "resources", ["availability_status"], unique=False
    )
    op.drop_column("resources", "archived_at")

    op.add_column(
        "resources",
        sa.Column(
            "provider_name",
            sa.String(length=255),
            nullable=True,
            comment="Organization or individual providing the resource",
        ),
    )
    op.execute(
        "UPDATE resources r SET provider_name = p.name FROM providers p WHERE p.id = r.provider_id"
    )
    op.alter_column("resources", "provider_name", nullable=False)
    op.drop_constraint("fk_resources_provider_id", "resources", type_="foreignkey")
    op.drop_index(op.f("ix_resources_provider_id"), table_name="resources")
    op.drop_column("resources", "provider_id")
    op.drop_index("uq_providers_name_lower", table_name="providers")
    op.drop_table("providers")
