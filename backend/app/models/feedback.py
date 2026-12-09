"""
Feedback models for training telemetry.
Implements 'Safe Design' (append-only, isolated from core matching).
STRICT SPEC: Separated User and Dispatcher feedback models.
"""

import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class UserFeedback(Base):
    """
    Telemetry from the reporter/user about extraction accuracy.
    Captured post-extraction, pre-dispatch.
    """

    __tablename__ = "feedback_user"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("crisis_requests.id"), nullable=False)

    # Did we understand the need/location/urgency?
    is_correct = Column(Boolean, nullable=False)

    # If not, what was wrong? (e.g. "Not fire, it's a flood")
    corrected_text = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationship (One-way for analysis, not used in live logic)
    request = relationship("CrisisRequest")


class DispatcherFeedback(Base):
    """
    Telemetry from the dispatcher about system performance.
    Captured post-dispatch.
    """

    __tablename__ = "feedback_dispatcher"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("crisis_requests.id"), nullable=False)

    # Ratings (1-5)
    extraction_rating = Column(Integer, nullable=True)  # How well did AI extract info?
    matching_rating = Column(Integer, nullable=True)  # How good were the resources?

    # Optional qualitative feedback
    comment = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationship
    request = relationship("CrisisRequest")


class ReporterCorrection(Base):
    """
    What the reporter corrected on submit, kept as labelled data (ADR 0017). The request's
    `extraction`, `urgency_analysis` and indexed columns hold the corrected values; this row keeps
    what the pipeline produced before the correction. Raw text: join `crisis_requests`.
    """

    __tablename__ = "reporter_corrections"

    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("crisis_requests.id"),
        primary_key=True,
        comment="One correction per request, made on submit",
    )
    corrected = Column(
        JSONB, nullable=False, comment="The reporter's input: need_type and/or location"
    )
    original_extraction = Column(
        JSONB, nullable=False, comment="EntityExtraction before the correction"
    )
    original_urgency = Column(
        JSONB, nullable=False, comment="UrgencyAnalysis before the correction"
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    request = relationship("CrisisRequest")
