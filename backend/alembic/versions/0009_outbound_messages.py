"""Outbound messages: the outbox every message to a reporter goes through.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12

Gameplan 8.5 (ADR 0032). Autogenerate found the table, its constraints and both indexes. By hand:
the two new enum types are created and dropped explicitly, and channel_enum (made by 0008) is
reused, not created again.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNEL = postgresql.ENUM("web", "telegram", "whatsapp", name="channel_enum", create_type=False)
KIND = postgresql.ENUM(
    "acknowledgement",
    "in_progress",
    "fulfilled",
    "cancelled",
    "duplicate",
    "reply",
    name="message_kind_enum",
    create_type=False,
)
STATE = postgresql.ENUM("pending", "sent", "failed", name="message_state_enum", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    KIND.create(bind, checkfirst=False)
    STATE.create(bind, checkfirst=False)
    op.create_table(
        "outbound_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "key",
            sa.String(length=255),
            nullable=False,
            comment="e.g. ack:<request>, in_progress:<request>, reply:<…>",
        ),
        sa.Column("channel", CHANNEL, nullable=False),
        sa.Column(
            "recipient",
            sa.String(length=255),
            nullable=False,
            comment="The channel's address: a Telegram chat id",
        ),
        sa.Column(
            "request_id",
            sa.UUID(),
            nullable=True,
            comment="The request it is about; null for a reply to a command",
        ),
        sa.Column("kind", KIND, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("state", STATE, server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="No sender may claim it before this: a retry's time, or a claim's lease",
        ),
        sa.Column(
            "last_error",
            sa.String(length=500),
            nullable=True,
            comment="Why it isn't sent, in plain words; never a URL",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempts >= 0", name="ck_outbound_messages_attempts_non_negative"),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["crisis_requests.id"],
            name="fk_outbound_messages_request_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key", name="uq_outbound_messages_key"),
    )
    op.create_index(
        "ix_outbound_messages_pending",
        "outbound_messages",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.create_index(
        "ix_outbound_messages_request_id", "outbound_messages", ["request_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_outbound_messages_request_id", table_name="outbound_messages")
    op.drop_index(
        "ix_outbound_messages_pending",
        table_name="outbound_messages",
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.drop_table("outbound_messages")
    bind = op.get_bind()
    STATE.drop(bind, checkfirst=False)
    KIND.drop(bind, checkfirst=False)
