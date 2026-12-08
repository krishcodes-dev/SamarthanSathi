"""Drop the unused feedback JSON columns from crisis_requests.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09

`crisis_requests.user_feedback` and `crisis_requests.dispatcher_feedback` were never written:
feedback lives in the `feedback_user` and `feedback_dispatcher` tables. Generated with
`alembic revision --autogenerate`, then tidied. The downgrade re-adds both columns as they were in
0001 (nullable JSONB with the same comments); they come back empty, which is all they ever held.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("crisis_requests", "dispatcher_feedback")
    op.drop_column("crisis_requests", "user_feedback")


def downgrade() -> None:
    op.add_column(
        "crisis_requests",
        sa.Column(
            "user_feedback",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Requester feedback: {is_correct, corrections, comment}",
        ),
    )
    op.add_column(
        "crisis_requests",
        sa.Column(
            "dispatcher_feedback",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Dispatcher ratings: {ratings, comment}",
        ),
    )
