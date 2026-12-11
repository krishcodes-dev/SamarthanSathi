"""Intake channels and reference codes: crisis_requests.channel and .reference_code, and the
inbound_messages table that makes intake idempotent.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-11

Gameplan 8.1 (ADR 0030). Autogenerate found the table, its index, the two columns and the unique
constraint. By hand: the enum type is created and dropped explicitly; the columns are added
nullable, backfilled (every existing request came from the web form, and gets a fresh code), then
made NOT NULL; the format CHECK, which autogenerate doesn't compare; and the downgrade drops the
enum last.
"""

import secrets
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNEL = postgresql.ENUM("web", "telegram", "whatsapp", name="channel_enum", create_type=False)
# A copy of services/reference_codes.py as it is today: a migration must not change when the app
# does. Crockford base32, 8 characters, shown as XXXX-XXXX.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # pragma: allowlist secret
CODE_PATTERN = "^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$"


def new_code() -> str:
    chars = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"{chars[:4]}-{chars[4:]}"


def upgrade() -> None:
    bind = op.get_bind()
    CHANNEL.create(bind)

    op.add_column("crisis_requests", sa.Column("channel", CHANNEL, nullable=True))
    op.add_column(
        "crisis_requests",
        sa.Column(
            "reference_code",
            sa.String(length=9),
            nullable=True,
            comment="What the reporter is given: XXXX-XXXX, random, for the public status lookup",
        ),
    )
    op.execute("UPDATE crisis_requests SET channel = 'web'")
    ids = bind.execute(sa.text("SELECT id FROM crisis_requests")).scalars().all()
    codes: set[str] = set()
    while len(codes) < len(ids):  # distinct; the table had none before
        codes.add(new_code())
    if ids:
        bind.execute(
            sa.text("UPDATE crisis_requests SET reference_code = :code WHERE id = :id"),
            [{"id": row_id, "code": code} for row_id, code in zip(ids, codes, strict=True)],
        )
    op.alter_column("crisis_requests", "channel", nullable=False)
    op.alter_column("crisis_requests", "reference_code", nullable=False)
    op.create_unique_constraint(
        "uq_crisis_requests_reference_code", "crisis_requests", ["reference_code"]
    )
    op.create_check_constraint(
        "ck_crisis_requests_reference_code_format",
        "crisis_requests",
        f"reference_code ~ '{CODE_PATTERN}'",
    )

    op.create_table(
        "inbound_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("channel", CHANNEL, nullable=False),
        sa.Column(
            "external_id",
            sa.String(length=255),
            nullable=False,
            comment="The channel's message id; the web form's own UUID",
        ),
        sa.Column(
            "sender",
            sa.String(length=255),
            nullable=True,
            comment="Who to reply to on the channel; null for the web",
        ),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["crisis_requests.id"],
            name="fk_inbound_messages_request_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "channel", "external_id", name="uq_inbound_messages_channel_external_id"
        ),
    )
    op.create_index(
        op.f("ix_inbound_messages_request_id"), "inbound_messages", ["request_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_inbound_messages_request_id"), table_name="inbound_messages")
    op.drop_table("inbound_messages")
    op.drop_constraint("ck_crisis_requests_reference_code_format", "crisis_requests", type_="check")
    op.drop_constraint("uq_crisis_requests_reference_code", "crisis_requests", type_="unique")
    op.drop_column("crisis_requests", "reference_code")
    op.drop_column("crisis_requests", "channel")
    CHANNEL.drop(op.get_bind())
