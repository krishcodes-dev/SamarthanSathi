"""
Database models for SamarthanSathi crisis-response system.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base

# ===== ENUMS =====


def enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    """Store enum values ("in_progress") in Postgres, not member names ("IN_PROGRESS")."""
    return [member.value for member in enum_cls]


class RequestStatus(str, enum.Enum):
    """Where a request is in its lifecycle. Moves only through services/lifecycle.py."""

    NEW = "new"  # nothing sent yet
    IN_PROGRESS = "in_progress"  # at least one dispatch, need not met yet
    FULFILLED = "fulfilled"  # need met; waits for a dispatcher to close it
    CLOSED = "closed"  # final
    CANCELLED = "cancelled"  # final, with a reason
    DUPLICATE = "duplicate"  # final, points at the request it repeats


class Channel(str, enum.Enum):
    """Where a request came in (gameplan 8.1): the web form, the Telegram bot (8B), WhatsApp
    (8C)."""

    WEB = "web"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"


class MessageKind(str, enum.Enum):
    """What an outbound message is (gameplan 8.5). The status kinds name the status they report."""

    ACKNOWLEDGEMENT = "acknowledgement"  # a new request: its code and what happens next
    IN_PROGRESS = "in_progress"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"
    DUPLICATE = "duplicate"
    REPLY = "reply"  # an answer to a command, a refused text or anything else; no request


class MessageState(str, enum.Enum):
    """Where an outbound message is. Moves only through services/outbox.py."""

    PENDING = "pending"  # written; not sent yet (or waiting for a retry)
    SENT = "sent"
    FAILED = "failed"  # refused, out of attempts, or expired


# A reference code as stored and shown: 8 Crockford base32 characters (no I, L, O or U) as
# XXXX-XXXX. services/reference_codes.py makes and reads them; the CHECK keeps the column honest.
REFERENCE_CODE_LENGTH = 9
REFERENCE_CODE_PATTERN = "^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$"


class ResourceType(str, enum.Enum):
    """Type of resource available."""

    MEDICAL = "medical"
    FOOD = "food"
    WATER = "water"
    SHELTER = "shelter"
    RESCUE = "rescue"
    TRANSPORT = "transport"
    BLANKETS = "blankets"
    OTHER = "other"


class Availability(str, enum.Enum):
    """Whether a resource can be dispatched. Derived from archived_at and stock, never stored."""

    AVAILABLE = "available"
    OUT_OF_STOCK = "out_of_stock"
    ARCHIVED = "archived"


def availability(archived_at: datetime | None, quantity_available: int) -> Availability:
    """Archived wins over stock: an archived resource is never offered, whatever it holds."""
    if archived_at is not None:
        return Availability.ARCHIVED
    if quantity_available <= 0:
        return Availability.OUT_OF_STOCK
    return Availability.AVAILABLE


# ===== MODELS =====


class CrisisRequest(Base):
    """
    Crisis request submitted by affected individuals or observers.

    Stores raw text input and AI-generated analysis (extraction + urgency).
    """

    __tablename__ = "crisis_requests"

    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Raw input
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[Channel] = mapped_column(
        Enum(Channel, name="channel_enum", values_callable=enum_values), nullable=False
    )
    reference_code: Mapped[str] = mapped_column(
        String(REFERENCE_CODE_LENGTH),
        nullable=False,
        comment="What the reporter is given: XXXX-XXXX, random, for the public status lookup",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # AI-generated analysis (stored as JSONB)
    extraction: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Entity extraction output: {need_type, location, quantity, contact, etc.}",
    )

    urgency_analysis: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Urgency scoring output: {score, level, reasoning, confidence}",
    )

    # Real columns for filtering and sorting (ADR 0003). They copy values that also appear in
    # the JSON payloads above; submit writes both from the same objects.
    urgency_score: Mapped[int] = mapped_column(Integer, nullable=False, comment="0-100")
    urgency_level: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True, comment="e.g. 'U1 - Critical'"
    )
    need_type: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Status tracking
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, name="request_status_enum", values_callable=enum_values),
        default=RequestStatus.NEW,
        nullable=False,
    )
    status_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Why a dispatcher set the current status (required to cancel)"
    )
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crisis_requests.id", name="fk_crisis_requests_duplicate_of"),
        nullable=True,
        comment="The request this one repeats; set exactly when status is duplicate",
    )

    # Quantities (gameplan 6.2). requested is the extraction's quantity, when it found one;
    # fulfilled is the sum of this request's dispatch logs, kept under the request's row lock.
    requested_quantity: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Units asked for; null when the message gives none"
    )
    fulfilled_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="Units dispatched so far: the sum of dispatch_logs.dispatched_quantity",
    )

    # Relationships
    dispatch_logs: Mapped[list["DispatchLog"]] = relationship(
        "DispatchLog", back_populates="request", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_crisis_requests_created_at", "created_at"),
        Index("ix_crisis_requests_location", "latitude", "longitude"),
        CheckConstraint(
            "requested_quantity > 0", name="ck_crisis_requests_requested_quantity_positive"
        ),
        CheckConstraint(
            "fulfilled_quantity >= 0", name="ck_crisis_requests_fulfilled_quantity_non_negative"
        ),
        CheckConstraint(
            "(status = 'duplicate') = (duplicate_of IS NOT NULL)",
            name="ck_crisis_requests_duplicate_of_iff_duplicate",
        ),
        CheckConstraint("duplicate_of <> id", name="ck_crisis_requests_not_duplicate_of_itself"),
        CheckConstraint(
            f"reference_code ~ '{REFERENCE_CODE_PATTERN}'",
            name="ck_crisis_requests_reference_code_format",
        ),
        UniqueConstraint("reference_code", name="uq_crisis_requests_reference_code"),
    )

    @property
    def remaining_quantity(self) -> int | None:
        """Units still needed; None when the requested quantity is unknown."""
        if self.requested_quantity is None:
            return None
        return max(self.requested_quantity - self.fulfilled_quantity, 0)

    def __repr__(self) -> str:
        return f"<CrisisRequest(id={self.id}, status={self.status.value})>"


# Queue indexes (defined after the class so they can use column expressions). Their sort
# directions match get_crisis_queue's ORDER BY urgency_score DESC, created_at ASC, so Postgres
# reads rows in order and stops at LIMIT instead of sorting.
# Filtered queue (?status_filter=...): equality on status, then the ORDER BY. Its leading column
# also serves plain status filters, so status has no separate index.
Index(
    "ix_crisis_requests_queue",
    CrisisRequest.status,
    CrisisRequest.urgency_score.desc(),
    CrisisRequest.created_at,
)
# Default queue (what the dashboard calls): status IN (NEW, IN_PROGRESS). A partial index over
# just the active rows serves the ORDER BY directly, which an IN list on the composite can't.
Index(
    "ix_crisis_requests_queue_active",
    CrisisRequest.urgency_score.desc(),
    CrisisRequest.created_at,
    postgresql_where=CrisisRequest.status.in_([RequestStatus.NEW, RequestStatus.IN_PROGRESS]),
)


class Provider(Base):
    """An organisation that holds resources. A name only: no contact or other personal data."""

    __tablename__ = "providers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    resources: Mapped[list["Resource"]] = relationship("Resource", back_populates="provider")

    __table_args__ = (
        # Unique ignoring case: "Sion Hospital" and "sion hospital" are one provider.
        Index("uq_providers_name_lower", func.lower(name), unique=True),
    )


class Resource(Base):
    """
    Available resource that can be dispatched to crisis locations.

    Represents physical resources (ambulances, food supplies, etc.) with
    quantity tracking and geolocation.
    """

    __tablename__ = "resources"

    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Resource metadata
    resource_type: Mapped[ResourceType] = mapped_column(
        Enum(ResourceType, name="resource_type_enum", values_callable=enum_values),
        nullable=False,
        index=True,  # Index for filtering by type
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("providers.id", name="fk_resources_provider_id"),
        nullable=False,
        index=True,
    )

    # Quantity tracking
    quantity_available: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="Current available quantity"
    )

    # Geolocation
    latitude: Mapped[float] = mapped_column(
        Float, nullable=False, comment="GPS latitude coordinate"
    )

    longitude: Mapped[float] = mapped_column(
        Float, nullable=False, comment="GPS longitude coordinate"
    )

    location_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Human-readable location (e.g., 'Andheri Fire Station')",
    )

    # Set when a dispatcher archives the resource: it is never matched or dispatched again until
    # restored, and its dispatch history stays (there is no delete).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Relationships. selectin: the provider's name comes with every load, in its own SELECT, so a
    # locked SELECT of a resource never locks its provider's row too.
    provider: Mapped[Provider] = relationship(Provider, back_populates="resources", lazy="selectin")
    dispatch_logs: Mapped[list["DispatchLog"]] = relationship(
        "DispatchLog", back_populates="resource"
    )

    @property
    def availability(self) -> Availability:
        return availability(self.archived_at, self.quantity_available)

    @property
    def provider_name(self) -> str:
        return self.provider.name

    # Indexes for geospatial and type-based queries
    __table_args__ = (
        # The matching query: one type, not archived, in stock (quantity_available > 0).
        Index(
            "ix_resources_matchable",
            "resource_type",
            "quantity_available",
            postgresql_where=text("archived_at IS NULL"),
        ),
        # Index for geospatial bounding box queries
        Index("ix_resources_location", "latitude", "longitude"),
        CheckConstraint(
            "quantity_available >= 0", name="ck_resources_quantity_available_non_negative"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<Resource(id={self.id}, type={self.resource_type.value}, "
            f"qty={self.quantity_available})>"
        )


class DispatchLog(Base):
    """
    Log of resource dispatches to crisis requests.

    Tracks which resources were dispatched to which requests, including
    quantity and timestamp for audit trail.
    """

    __tablename__ = "dispatch_logs"

    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Foreign keys
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crisis_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,  # Index for request-based queries
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        # RESTRICT: a resource with dispatch history can't be deleted (archive it instead).
        ForeignKey("resources.id", ondelete="RESTRICT", name="dispatch_logs_resource_id_fkey"),
        nullable=False,
        index=True,  # Index for resource-based queries
    )

    # Dispatch details
    dispatched_quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Quantity of resource dispatched"
    )

    dispatched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Optional notes
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Additional dispatch notes or instructions"
    )

    # Relationships
    request: Mapped["CrisisRequest"] = relationship("CrisisRequest", back_populates="dispatch_logs")

    resource: Mapped["Resource"] = relationship("Resource", back_populates="dispatch_logs")

    # Index for time-based audit queries
    __table_args__ = (
        Index("ix_dispatch_logs_dispatched_at", "dispatched_at"),
        CheckConstraint(
            "dispatched_quantity > 0", name="ck_dispatch_logs_dispatched_quantity_positive"
        ),
    )

    def __repr__(self) -> str:
        return f"<DispatchLog(id={self.id}, qty={self.dispatched_quantity})>"


class InboundMessage(Base):
    """One message a channel delivered, and the request it made (gameplan 8.1). The unique
    (channel, external_id) makes intake idempotent: a redelivery finds this row. No message text:
    the request holds it. Written in the request's own transaction, so one never exists without
    the other."""

    __tablename__ = "inbound_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    channel: Mapped[Channel] = mapped_column(
        Enum(Channel, name="channel_enum", values_callable=enum_values), nullable=False
    )
    external_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="The channel's message id; the web form's own UUID"
    )
    sender: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Who to reply to on the channel; null for the web"
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crisis_requests.id", ondelete="CASCADE", name="fk_inbound_messages_request_id"),
        nullable=False,
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("channel", "external_id", name="uq_inbound_messages_channel_external_id"),
    )


# The sweep's partial index condition; outside the class, whose `text` column shadows text().
PENDING_ONLY = text("state = 'pending'")


class OutboundMessage(Base):
    """One message to a reporter on their channel (gameplan 8.5, ADR 0032): the outbox. Written in
    the transaction of the change that causes it, so it exists exactly when the change does; sent
    after the commit by services/outbox.py. The unique key makes every message idempotent: writing
    a key that exists does nothing."""

    __tablename__ = "outbound_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    key: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="e.g. ack:<request>, in_progress:<request>, reply:<…>"
    )
    channel: Mapped[Channel] = mapped_column(
        Enum(Channel, name="channel_enum", values_callable=enum_values, create_type=False),
        nullable=False,
    )
    recipient: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="The channel's address: a Telegram chat id"
    )
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "crisis_requests.id", ondelete="CASCADE", name="fk_outbound_messages_request_id"
        ),
        nullable=True,
        index=True,
        comment="The request it is about; null for a reply to a command",
    )
    kind: Mapped[MessageKind] = mapped_column(
        Enum(MessageKind, name="message_kind_enum", values_callable=enum_values), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[MessageState] = mapped_column(
        Enum(MessageState, name="message_state_enum", values_callable=enum_values),
        nullable=False,
        server_default=MessageState.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="No sender may claim it before this: a retry's time, or a claim's lease",
    )
    last_error: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="Why it isn't sent, in plain words; never a URL"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("key", name="uq_outbound_messages_key"),
        CheckConstraint("attempts >= 0", name="ck_outbound_messages_attempts_non_negative"),
        # The startup sweep reads only what is still pending.
        Index(
            "ix_outbound_messages_pending",
            "created_at",
            postgresql_where=PENDING_ONLY,
        ),
    )
