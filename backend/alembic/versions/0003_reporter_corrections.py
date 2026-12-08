"""Store the reporter's corrections made on submit.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09

One row per corrected request: the reporter's input and the extraction and urgency analysis the
pipeline produced before the correction (ADR 0017). Generated with `alembic revision
--autogenerate`, then tidied. The downgrade drops the table and the corrections in it; the
requests themselves keep their corrected values.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reporter_corrections",
        sa.Column(
            "request_id",
            sa.UUID(),
            nullable=False,
            comment="One correction per request, made on submit",
        ),
        sa.Column(
            "corrected",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The reporter's input: need_type and/or location",
        ),
        sa.Column(
            "original_extraction",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="EntityExtraction before the correction",
        ),
        sa.Column(
            "original_urgency",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="UrgencyAnalysis before the correction",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["request_id"], ["crisis_requests.id"]),
        sa.PrimaryKeyConstraint("request_id"),
    )


def downgrade() -> None:
    op.drop_table("reporter_corrections")
