"""Audit trail (gameplan 6.5): one row per change, written in the same transaction as the change."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, Index, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.database import Base


class AuditEvent(Base):
    """Who changed what, and when. Never holds a request's message text."""

    __tablename__ = "audit_events"

    # A sequence, not a UUID: events of one transaction share occurred_at (now() is the
    # transaction's start), and the id still orders them as they were written.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    actor: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="The id of the user who did it; null for a public caller",
    )
    action: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="e.g. dispatched, status_changed"
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="e.g. request")
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    changes: Mapped[dict] = mapped_column(
        JSONB, nullable=False, comment="{before: {...}, after: {...}}: the values that changed"
    )

    __table_args__ = (
        # One entity's history, in order: what a request's detail page reads.
        Index("ix_audit_events_entity", "entity_type", "entity_id", "id"),
        # The audit log filtered to one kind of subject, newest first (GET /audit?entity_type=).
        # Unfiltered, it reads the primary key backwards.
        Index("ix_audit_events_type_id", "entity_type", "id"),
    )
