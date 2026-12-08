"""baseline

Revision ID: 0001
Revises:
Create Date: 2026-12-08

Generated with `alembic revision --autogenerate`, then edited by hand:
- Enum types are created and dropped explicitly. Autogenerate's downgrade left them behind,
  so `downgrade base` followed by `upgrade head` failed with "type already exists".
- Enums store the Python enums' values (new, in_progress, ...), the same strings the API returns.
  The models pass `values_callable` so SQLAlchemy binds values instead of member names.
- Every timestamp is timestamptz with server_default now(), including the feedback tables.
- CHECK constraints from gameplan step 1.4 are named so later migrations can drop them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

request_status_enum = postgresql.ENUM(
    "new", "in_progress", "dispatched", "resolved", "invalid", name="request_status_enum"
)
resource_type_enum = postgresql.ENUM(
    "medical",
    "food",
    "water",
    "shelter",
    "rescue",
    "transport",
    "blankets",
    "other",
    name="resource_type_enum",
)
availability_status_enum = postgresql.ENUM(
    "available", "partially_available", "unavailable", "dispatched", name="availability_status_enum"
)
ENUMS = (request_status_enum, resource_type_enum, availability_status_enum)


def _enum_ref(enum: postgresql.ENUM) -> postgresql.ENUM:
    """Reference an enum type in a column without creating it again."""
    return postgresql.ENUM(*enum.enums, name=enum.name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind, checkfirst=False)

    op.create_table(
        "crisis_requests",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "extraction",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Entity extraction output: {need_type, location, quantity, contact, etc.}",
        ),
        sa.Column(
            "urgency_analysis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Urgency scoring output: {score, level, reasoning, confidence}",
        ),
        sa.Column("urgency_score", sa.Integer(), nullable=False, comment="0-100"),
        sa.Column(
            "urgency_level", sa.String(length=32), nullable=False, comment="e.g. 'U1 - Critical'"
        ),
        sa.Column("need_type", sa.String(length=32), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column(
            "user_feedback",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Requester feedback: {is_correct, corrections, comment}",
        ),
        sa.Column(
            "dispatcher_feedback",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Dispatcher ratings: {ratings, comment}",
        ),
        sa.Column("status", _enum_ref(request_status_enum), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_crisis_requests_created_at", "crisis_requests", ["created_at"])
    op.create_index("ix_crisis_requests_location", "crisis_requests", ["latitude", "longitude"])
    op.create_index(op.f("ix_crisis_requests_need_type"), "crisis_requests", ["need_type"])
    # Sort directions match the queue's ORDER BY urgency_score DESC, created_at ASC.
    op.create_index(
        "ix_crisis_requests_queue",
        "crisis_requests",
        ["status", sa.text("urgency_score DESC"), "created_at"],
    )
    op.create_index(
        "ix_crisis_requests_queue_active",
        "crisis_requests",
        [sa.text("urgency_score DESC"), "created_at"],
        postgresql_where=sa.text("status IN ('new', 'in_progress')"),
    )
    op.create_index(op.f("ix_crisis_requests_urgency_level"), "crisis_requests", ["urgency_level"])

    op.create_table(
        "resources",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("resource_type", _enum_ref(resource_type_enum), nullable=False),
        sa.Column(
            "provider_name",
            sa.String(length=255),
            nullable=False,
            comment="Organization or individual providing the resource",
        ),
        sa.Column(
            "quantity_available",
            sa.Integer(),
            nullable=False,
            comment="Current available quantity",
        ),
        sa.Column("latitude", sa.Float(), nullable=False, comment="GPS latitude coordinate"),
        sa.Column("longitude", sa.Float(), nullable=False, comment="GPS longitude coordinate"),
        sa.Column(
            "location_name",
            sa.String(length=255),
            nullable=False,
            comment="Human-readable location (e.g., 'Andheri Fire Station')",
        ),
        sa.Column("availability_status", _enum_ref(availability_status_enum), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_updated",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity_available >= 0", name="ck_resources_quantity_available_non_negative"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_resources_availability_status"), "resources", ["availability_status"])
    op.create_index("ix_resources_location", "resources", ["latitude", "longitude"])
    op.create_index(op.f("ix_resources_resource_type"), "resources", ["resource_type"])
    op.create_index(
        "ix_resources_type_availability", "resources", ["resource_type", "availability_status"]
    )

    op.create_table(
        "dispatch_logs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("resource_id", sa.UUID(), nullable=False),
        sa.Column(
            "dispatched_quantity",
            sa.Integer(),
            nullable=False,
            comment="Quantity of resource dispatched",
        ),
        sa.Column(
            "dispatched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "notes", sa.Text(), nullable=True, comment="Additional dispatch notes or instructions"
        ),
        sa.CheckConstraint(
            "dispatched_quantity > 0", name="ck_dispatch_logs_dispatched_quantity_positive"
        ),
        sa.ForeignKeyConstraint(["request_id"], ["crisis_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dispatch_logs_dispatched_at", "dispatch_logs", ["dispatched_at"])
    op.create_index(op.f("ix_dispatch_logs_request_id"), "dispatch_logs", ["request_id"])
    op.create_index(op.f("ix_dispatch_logs_resource_id"), "dispatch_logs", ["resource_id"])

    op.create_table(
        "feedback_dispatcher",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("extraction_rating", sa.Integer(), nullable=True),
        sa.Column("matching_rating", sa.Integer(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["request_id"], ["crisis_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "feedback_user",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("corrected_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["request_id"], ["crisis_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    # Drop in reverse dependency order; dropping a table drops its indexes and constraints.
    op.drop_table("feedback_user")
    op.drop_table("feedback_dispatcher")
    op.drop_table("dispatch_logs")
    op.drop_table("resources")
    op.drop_table("crisis_requests")

    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind, checkfirst=False)
