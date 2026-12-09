"""
Pydantic schemas for SamarthanSathi crisis-response system.

These schemas define the API contract for request/response validation.
"""

from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.crisis import RequestStatus, ResourceType

# Longest corrected place name accepted; Mumbai landmark and area names are far shorter.
MAX_CORRECTED_LOCATION_CHARS = 200

# ===== ENTITY EXTRACTION SCHEMAS =====


class EntityExtraction(BaseModel):
    """
    Output schema for entity extraction from crisis text.

    Represents the structured information extracted from raw crisis messages.
    """

    model_config = ConfigDict(from_attributes=True)

    need_type: str | None = Field(
        None,
        description="Type of need (medical, food, water, shelter, etc.)",
        examples=["medical", "food"],
    )
    need_type_confidence: float | None = Field(
        None, ge=0.0, le=1.0, description="Confidence score for need type extraction"
    )

    quantity: int | None = Field(
        None, description="Quantity requested (number of units/people)", examples=[50, 100]
    )
    quantity_confidence: float | None = Field(
        None, ge=0.0, le=1.0, description="Confidence score for quantity extraction"
    )

    location: str | None = Field(
        None, description="Extracted location name", examples=["Andheri East", "Near Malad Station"]
    )
    location_confidence: float | None = Field(
        None, ge=0.0, le=1.0, description="Confidence score for location extraction"
    )
    location_alternatives: list[dict[str, Any]] | None = Field(
        None, description="Alternative location matches if ambiguous"
    )

    latitude: float | None = Field(None, ge=-90.0, le=90.0, description="Resolved GPS latitude")
    longitude: float | None = Field(None, ge=-180.0, le=180.0, description="Resolved GPS longitude")

    contact: str | None = Field(
        None, description="Extracted contact phone number", examples=["+919876543210"]
    )

    affected_count: str | None = Field(
        None,
        description="Number of people affected (may be text like 'multiple')",
        examples=["50", "multiple", "unknown"],
    )

    overall_confidence: float | None = Field(
        None, ge=0.0, le=1.0, description="Overall confidence score across all entities"
    )

    flags: list[str] | None = Field(None, description="Confidence warnings or data quality flags")


class UrgencyAnalysis(BaseModel):
    """
    Output schema for urgency scoring analysis.

    Provides urgency score, level, and explainability.
    """

    model_config = ConfigDict(from_attributes=True)

    score: int = Field(
        ..., ge=0, le=100, description="Urgency score (0-100)", examples=[95, 60, 20]
    )

    level: str = Field(
        ...,
        description="Urgency level classification",
        examples=["U1 - Critical", "U2 - Urgent", "U3 - Moderate"],
    )

    reasoning: list[str] = Field(
        ...,
        description="Itemized reasoning for urgency score",
        examples=[["Life-threatening keywords detected (+50)", "Critical need type: rescue (+30)"]],
    )

    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence in urgency assessment", examples=[0.92]
    )

    flags: list[str] | None = Field(
        None,
        description="Warning flags or missing information",
        examples=[["Missing contact information"]],
    )


# ===== CRISIS REQUEST SCHEMAS =====


class CrisisMessage(BaseModel):
    """A crisis message to analyse: the preview body, and the base of the submit body."""

    model_config = ConfigDict(from_attributes=True)

    raw_text: str = Field(
        ...,
        min_length=10,
        max_length=5000,
        description="Raw crisis message text",
        examples=[
            "Need 50 blankets urgently near Andheri station. 20 families affected. "
            "Contact: 9876543210"
        ],
    )


class CrisisRequestCreate(CrisisMessage):
    """Schema for creating a new crisis request."""

    corrections: "SubmitCorrections | None" = Field(
        None, description="The reporter's corrections to the preview; omit when it was right"
    )


class SubmitCorrections(BaseModel):
    """
    The fields the confirmation dialog lets the reporter correct. Each one set replaces the
    extracted value; the original extraction is stored alongside (ADR 0017).
    """

    model_config = ConfigDict(extra="forbid")

    need_type: ResourceType | None = Field(None, description="The correct need type")
    location: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=MAX_CORRECTED_LOCATION_CHARS
            ),
        ]
        | None
    ) = Field(None, description="The correct place, resolved like an extracted one")

    @model_validator(mode="after")
    def at_least_one(self) -> Self:
        if self.need_type is None and self.location is None:
            raise ValueError("corrections must set need_type or location")
        return self


class RequestPreviewResponse(BaseModel):
    """Schema for request preview (no persistence)."""

    preview_id: str
    raw_text: str
    extraction: EntityExtraction | None = None
    urgency_analysis: UrgencyAnalysis | None = None
    flags: list[str] = []


class CrisisRequestResponse(BaseModel):
    """Schema for crisis request API response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    raw_text: str
    created_at: datetime
    updated_at: datetime
    status: RequestStatus

    extraction: EntityExtraction | None = None
    urgency_analysis: UrgencyAnalysis | None = None


class CrisisRequestQueueItem(BaseModel):
    """Schema for crisis request in queue listing."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    raw_text: str
    created_at: datetime
    status: RequestStatus
    urgency_score: int | None = Field(None, description="Urgency score 0-100")
    urgency_level: str | None = Field(None, description="Urgency level (U1-U5)")
    dispatched_quantity: int = Field(..., description="Quantity dispatched")
    request_status: RequestStatus = Field(..., description="New status of request")
    need_type: str | None = Field(None, description="Type of need")
    location: str | None = Field(None, description="Location string")
    urgency_analysis: dict | None = Field(None, description="Full urgency analysis object")
    extraction: dict | None = Field(None, description="Full extraction object")

    @classmethod
    def model_validate(cls, obj):
        """Custom validation to extract nested fields."""
        data = {
            "id": obj.id,
            "raw_text": obj.raw_text,
            "created_at": obj.created_at,
            "status": obj.status,
            # Map alias for frontend table
            "request_status": obj.status,
            "dispatched_quantity": 0,  # Default to 0 for list view
        }

        # Include full urgency_analysis object for frontend reasoning panel
        if obj.urgency_analysis:
            data["urgency_analysis"] = obj.urgency_analysis
            data["urgency_score"] = obj.urgency_analysis.get("score")
            data["urgency_level"] = obj.urgency_analysis.get("level")

        # Include full extraction object for frontend
        if obj.extraction:
            data["extraction"] = obj.extraction
            data["need_type"] = obj.extraction.get("need_type")
            data["location"] = obj.extraction.get("location")

        return cls(**data)


class ResourceMatchResponse(BaseModel):
    """Schema for resource match result."""

    resource_id: UUID
    provider_name: str
    resource_type: str
    quantity_available: int
    location_name: str
    distance_km: float
    match_score: float = Field(..., ge=0.0, le=1.0, description="Match score 0-1")
    is_partial_fulfillment: bool
    fulfillment_ratio: float = Field(..., ge=0.0, le=1.0)
    reasoning: list[str]


class DispatchResponse(BaseModel):
    """Schema for dispatch operation response."""

    dispatch_id: UUID
    request_id: UUID
    resource_id: UUID
    quantity_dispatched: int
    resource_provider: str
    dispatched_at: datetime
    notes: str | None = None
    message: str


# ===== FEEDBACK SCHEMAS =====


class UserFeedbackSubmit(BaseModel):
    """Schema for user confirmation/correction feedback"""

    request_id: UUID
    is_correct: bool
    corrected_text: str | None = None

    model_config = ConfigDict(from_attributes=True)


class DispatcherFeedbackSubmit(BaseModel):
    """Schema for dispatcher performance rating feedback"""

    request_id: UUID
    extraction_rating: int | None = Field(None, ge=1, le=5)
    matching_rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = None

    model_config = ConfigDict(from_attributes=True)
