"""
Database models for SamarthanSathi crisis-response system.
"""

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    String,
    Integer,
    Float,
    Enum,
    Text,
    ForeignKey,
    Index,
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
    """Status of a crisis request."""

    NEW = "new"
    IN_PROGRESS = "in_progress"  # Resource dispatched but request not fully resolved
    DISPATCHED = "dispatched"
    RESOLVED = "resolved"
    INVALID = "invalid"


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


class AvailabilityStatus(str, enum.Enum):
    """Availability status of a resource."""

    AVAILABLE = "available"
    PARTIALLY_AVAILABLE = "partially_available"
    UNAVAILABLE = "unavailable"
    DISPATCHED = "dispatched"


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

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # AI-generated analysis (stored as JSONB)
    extraction: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Entity extraction output: {need_type, location, quantity, contact, etc.}",
    )

    urgency_analysis: Mapped[Optional[dict]] = mapped_column(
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
    need_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Feedback for training (User-in-the-loop)
    user_feedback: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True, comment="Requester feedback: {is_correct, corrections, comment}"
    )

    dispatcher_feedback: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True, comment="Dispatcher ratings: {ratings, comment}"
    )

    # Status tracking
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, name="request_status_enum", values_callable=enum_values),
        default=RequestStatus.NEW,
        nullable=False,
    )

    # Relationships
    dispatch_logs: Mapped[list["DispatchLog"]] = relationship(
        "DispatchLog", back_populates="request", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_crisis_requests_created_at", "created_at"),
        Index("ix_crisis_requests_location", "latitude", "longitude"),
    )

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

    provider_name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="Organization or individual providing the resource"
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

    # Status
    availability_status: Mapped[AvailabilityStatus] = mapped_column(
        Enum(AvailabilityStatus, name="availability_status_enum", values_callable=enum_values),
        default=AvailabilityStatus.AVAILABLE,
        nullable=False,
        index=True,  # Index for filtering by availability
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Relationships
    dispatch_logs: Mapped[list["DispatchLog"]] = relationship(
        "DispatchLog", back_populates="resource", cascade="all, delete-orphan"
    )

    # Indexes for geospatial and type-based queries
    __table_args__ = (
        # Composite index for resource matching queries
        Index("ix_resources_type_availability", "resource_type", "availability_status"),
        # Index for geospatial bounding box queries
        Index("ix_resources_location", "latitude", "longitude"),
        CheckConstraint(
            "quantity_available >= 0", name="ck_resources_quantity_available_non_negative"
        ),
    )

    def __repr__(self) -> str:
        return f"<Resource(id={self.id}, type={self.resource_type.value}, qty={self.quantity_available})>"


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
        ForeignKey("resources.id", ondelete="CASCADE"),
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
    notes: Mapped[Optional[str]] = mapped_column(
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
