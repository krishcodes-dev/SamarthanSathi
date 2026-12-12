"""
Pydantic schemas for SamarthanSathi crisis-response system.

These schemas define the API contract for request/response validation.
"""

from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    computed_field,
    model_validator,
)

from app.models.crisis import (
    Availability,
    Channel,
    MessageKind,
    MessageState,
    RequestStatus,
    ResourceType,
)
from app.models.user import Role
from app.schemas.base import InputModel
from app.services.lifecycle import Action, allowed_actions
from app.services.masking import mask_changes, mask_phones
from app.utils.geo import MUMBAI_SERVICE_REGION, in_service_region

# Longest message accepted, and so longest corrected text a reporter can send as feedback.
MAX_MESSAGE_CHARS = 5000
# Longest comment a dispatcher can leave with a rating: a paragraph.
MAX_FEEDBACK_COMMENT_CHARS = 2000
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


class CrisisMessage(InputModel):
    """A crisis message to analyse: the preview body, and the base of the submit body."""

    model_config = ConfigDict(from_attributes=True)

    raw_text: str = Field(
        ...,
        min_length=10,
        max_length=MAX_MESSAGE_CHARS,
        description="Raw crisis message text",
        examples=[
            "Need 50 blankets urgently near Andheri station. 20 families affected. "
            "Contact: 9876543210"
        ],
    )


class CrisisRequestCreate(CrisisMessage):
    """Schema for creating a new crisis request."""

    client_message_id: UUID | None = Field(
        None,
        description="The form's id for this message (ADR 0030): the same id again returns the "
        "request it made (200) instead of making another. A new text or new corrections need a "
        "new id. Omitted: the server makes one, so every call creates a request",
    )
    corrections: "SubmitCorrections | None" = Field(
        None, description="The reporter's corrections to the preview; omit when it was right"
    )


class SubmitCorrections(InputModel):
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


class RequestQuantities(BaseModel):
    """How much a request asked for and how much has been sent (gameplan 6.2)."""

    model_config = ConfigDict(from_attributes=True)

    requested_quantity: int | None = Field(
        None, description="Units asked for; null when the message gives none"
    )
    fulfilled_quantity: int = Field(..., description="Units dispatched so far")
    remaining_quantity: int | None = Field(
        None, description="requested - fulfilled, never below 0; null when requested is unknown"
    )


# The extraction's fields that copy words from the message, so can copy a phone number: the contact,
# and the place or the count of people when the extraction mistakes a number for one ("rescue for
# 9876543210 people").
EXTRACTED_TEXT_FIELDS = ("contact", "location", "affected_count")


class MaskedRequest(BaseModel):
    """A stored request leaving the API: phone numbers masked in the message, the extraction's text
    (EXTRACTED_TEXT_FIELDS) and the reason a dispatcher gave for its status (gameplan 8.6, ADR
    0031). The one place a request's masking happens; preview, which stores nothing and echoes the
    caller's own text, doesn't use it."""

    @model_validator(mode="after")
    def mask_phone_numbers(self) -> Self:
        self.raw_text = mask_phones(self.raw_text)
        if getattr(self, "status_reason", None):  # the queue item doesn't carry it
            self.status_reason = mask_phones(self.status_reason)
        if self.extraction is not None:
            # A copy: pydantic reuses an EntityExtraction it is given, and that one isn't ours.
            self.extraction = self.extraction.model_copy(
                update={
                    field: mask_phones(getattr(self.extraction, field))
                    for field in EXTRACTED_TEXT_FIELDS
                }
            )
        return self


REFERENCE_CODE_DESCRIPTION = "The reporter's reference code, XXXX-XXXX (ADR 0030)"


CHANNEL_DESCRIPTION = "Where it came in: web, telegram or whatsapp"


class CrisisRequestResponse(RequestQuantities, MaskedRequest):
    """Schema for crisis request API response. Phone numbers are masked."""

    id: UUID
    reference_code: str = Field(..., description=REFERENCE_CODE_DESCRIPTION)
    channel: Channel = Field(..., description=CHANNEL_DESCRIPTION)
    raw_text: str = Field(..., description="The message, phone numbers masked")
    created_at: datetime
    updated_at: datetime
    status: RequestStatus
    status_reason: str | None = Field(
        None, description="Why a dispatcher set this status, phone numbers masked"
    )
    duplicate_of: UUID | None = Field(None, description="The request this one repeats")

    extraction: EntityExtraction | None = None
    urgency_analysis: UrgencyAnalysis | None = None

    # The caller's role; set by `for_caller`. None (signed out) allows no action.
    _role: Role | None = PrivateAttr(None)

    @classmethod
    def for_caller(cls, request: Any, role: Role | None) -> Self:
        response = cls.model_validate(request)
        response._role = role
        return response

    @computed_field(  # type: ignore[prop-decorator]
        description="What this caller may do now, by the same checks the routes make "
        "(empty when signed out)"
    )
    @property
    def allowed_actions(self) -> list[Action]:
        return allowed_actions(
            self.status, self.requested_quantity, self.fulfilled_quantity, self._role
        )


class CrisisRequestQueueItem(RequestQuantities, MaskedRequest):
    """One queue row. Every field but the two explanation payloads is a real column (ADR 0003).
    Phone numbers are masked."""

    id: UUID
    reference_code: str = Field(..., description=REFERENCE_CODE_DESCRIPTION)
    channel: Channel = Field(..., description=CHANNEL_DESCRIPTION)
    raw_text: str = Field(..., description="The message, phone numbers masked")
    created_at: datetime
    status: RequestStatus
    urgency_score: int = Field(..., description="Urgency score 0-100")
    urgency_level: str = Field(..., description="Urgency level, e.g. 'U1 - Critical'")
    need_type: str | None = Field(None, description="Type of need")
    extraction: EntityExtraction | None = Field(
        None, description="The stored extraction, for display (place, contact, flags)"
    )
    urgency_analysis: UrgencyAnalysis | None = Field(
        None, description="The stored urgency analysis, for display (reasoning)"
    )


class StatusLookupResponse(BaseModel):
    """The public status lookup (gameplan 8.2): nothing about the report but where it stands."""

    code: str = Field(..., description="The code looked up, as stored: XXXX-XXXX")
    status: RequestStatus = Field(
        ..., description="Never duplicate: a merged report shows the status of the one it repeats"
    )
    status_changed_at: datetime = Field(
        ..., description="When that status was set (the report's arrival, if it never changed)"
    )
    merged: bool = Field(..., description="This report repeated another, whose status is shown")
    sentence: str = Field(
        ...,
        description="Where it stands in plain words for the reporter, the same on every channel",
    )
    merged_note: str | None = Field(None, description="A merged report's explanation; else null")


class OutboundMessageItem(BaseModel):
    """A message to a request's reporter, for the dashboard (gameplan 8.5). Never the recipient,
    and never the text: the kind says what it was."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: MessageKind = Field(
        ..., description="acknowledgement, or the status it reported: in_progress, fulfilled, …"
    )
    channel: Channel
    state: MessageState = Field(..., description="pending (or waiting to retry), sent or failed")
    created_at: datetime
    sent_at: datetime | None = None
    attempts: int
    last_error: str | None = Field(None, description="Why it isn't sent, in plain words")


class ResourceMatchResponse(BaseModel):
    """Schema for resource match result."""

    resource_id: UUID
    provider_id: UUID
    provider_name: str
    availability: Availability = Field(
        ..., description="Derived: archived, out_of_stock or available (only available is matched)"
    )
    resource_type: str
    quantity_available: int
    location_name: str
    distance_km: float
    match_score: float = Field(..., ge=0.0, le=1.0, description="Match score 0-1")
    is_partial_fulfillment: bool
    fulfillment_ratio: float = Field(..., ge=0.0, le=1.0)
    reasoning: list[str]


class RequestMatchesResponse(RequestQuantities):
    """Matches for a request, scored against its remaining need."""

    matches: list[ResourceMatchResponse]


class MaskedNotes(BaseModel):
    """A dispatch leaving the API: phone numbers masked in the notes the dispatcher typed (ADR
    0031)."""

    notes: str | None = Field(None, description="The dispatcher's notes, phone numbers masked")

    @model_validator(mode="after")
    def mask_phone_numbers(self) -> Self:
        self.notes = mask_phones(self.notes)
        return self


class DispatchResponse(RequestQuantities, MaskedNotes):
    """Schema for dispatch operation response. The quantities are the request's after this one."""

    dispatch_id: UUID
    request_id: UUID
    resource_id: UUID
    quantity_dispatched: int
    resource_provider: str
    dispatched_at: datetime
    message: str
    request_status: RequestStatus = Field(
        ..., description="The request's status after this dispatch (fulfilled once the need is met)"
    )


class DispatchLogItem(MaskedNotes):
    """One dispatch in a request's history."""

    dispatch_id: UUID
    resource_id: UUID
    resource_provider: str
    quantity_dispatched: int
    dispatched_at: datetime


class AuditEventItem(BaseModel):
    """One entry in a request's timeline: what changed, before and after."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor: str | None = Field(
        None, description="The id of the user who did it; null for a public caller"
    )
    actor_email: str | None = Field(
        None, description="The actor's email; null for a public caller or a user that is gone"
    )
    action: str = Field(
        ...,
        description="A request's dispatched, status_changed or quantity_corrected; a resource's "
        "resource_created, resource_updated, stock_changed, resource_archived or "
        "resource_restored; a provider's provider_created or provider_renamed",
    )
    changes: dict[str, Any] = Field(
        ...,
        description="{before: {...}, after: {...}}; phone numbers masked in reason and notes",
    )

    @model_validator(mode="after")
    def mask_phone_numbers(self) -> Self:
        self.changes = mask_changes(self.changes)
        return self


class AuditLogItem(AuditEventItem):
    """One entry in the admins' audit log: the event and a readable name for what it changed."""

    entity_type: Literal["request", "resource", "provider"]
    entity_id: UUID
    entity_label: str = Field(
        ...,
        description="A request: its need and place. A resource: its provider and place. A "
        "provider: its name. Never a request's message text or contact details.",
    )
    resource_label: str | None = Field(
        None, description="A dispatch: the resource it came from (its provider and place)"
    )


class ResourceDispatchItem(MaskedNotes):
    """One dispatch in a resource's history: where its units went."""

    dispatch_id: UUID
    request_id: UUID
    request_label: str = Field(..., description="The request's need and place")
    quantity_dispatched: int
    dispatched_at: datetime


# Longest reason a dispatcher can give for a status change: a sentence or two, not a report.
MAX_STATUS_REASON_CHARS = 500


class StatusChange(InputModel):
    """A dispatcher's status change (the manual transitions in services/lifecycle.py)."""

    model_config = ConfigDict(extra="forbid")

    status: RequestStatus
    reason: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=MAX_STATUS_REASON_CHARS
            ),
        ]
        | None
    ) = Field(None, description="Why; required to cancel")
    duplicate_of: UUID | None = Field(
        None, description="The request this one repeats; required with status duplicate"
    )


# Most units one call may set or move: far above any real need or stock, and keeps every value
# well inside a Postgres integer.
MAX_UNITS = 1_000_000
# Longest provider or location name: the columns are VARCHAR(255).
MAX_NAME_CHARS = 255

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_CHARS)
]
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_STATUS_REASON_CHARS)
]


class QuantityCorrection(InputModel):
    """A dispatcher's correction of how many units a request needs."""

    model_config = ConfigDict(extra="forbid")

    requested_quantity: int = Field(..., gt=0, le=MAX_UNITS)
    reason: Reason | None = Field(None, description="Why, e.g. 'caller rang back: 6 people'")


# ===== PROVIDERS AND RESOURCES =====


class ProviderWrite(InputModel):
    """Create or rename a provider."""

    model_config = ConfigDict(extra="forbid")

    name: Name


class ProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime


def check_region(latitude: float | None, longitude: float | None) -> None:
    """Both coordinates or neither; given ones must lie in the service region."""
    if (latitude is None) != (longitude is None):
        raise ValueError("latitude and longitude go together: give both or neither")
    if latitude is not None and not in_service_region(latitude, longitude):
        raise ValueError(
            f"({latitude}, {longitude}) is outside the Mumbai service region "
            f"(lat {MUMBAI_SERVICE_REGION[0]}..{MUMBAI_SERVICE_REGION[1]}, "
            f"lng {MUMBAI_SERVICE_REGION[2]}..{MUMBAI_SERVICE_REGION[3]})"
        )


class ResourceCreate(InputModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: UUID
    resource_type: ResourceType
    quantity_available: int = Field(..., ge=0, le=MAX_UNITS)
    location_name: Name
    latitude: float
    longitude: float

    @model_validator(mode="after")
    def coordinates_in_region(self) -> Self:
        check_region(self.latitude, self.longitude)
        return self


class ResourceUpdate(InputModel):
    """The descriptive fields. The type is fixed once created and stock moves only through
    /stock, so neither is accepted here (extra="forbid": 422)."""

    model_config = ConfigDict(extra="forbid")

    provider_id: UUID | None = None
    location_name: Name | None = None
    latitude: float | None = None
    longitude: float | None = None

    @model_validator(mode="after")
    def coordinates_in_region(self) -> Self:
        check_region(self.latitude, self.longitude)
        return self


class StockChange(InputModel):
    """A signed change to a resource's stock, never an absolute value (ADR 0026)."""

    model_config = ConfigDict(extra="forbid")

    change: int = Field(
        ..., ge=-MAX_UNITS, le=MAX_UNITS, description="Units added (+) or removed (-)"
    )
    reason: Reason

    @model_validator(mode="after")
    def not_zero(self) -> Self:
        if self.change == 0:
            raise ValueError("change must not be 0")
        return self


class ResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    provider_name: str
    resource_type: ResourceType
    quantity_available: int
    location_name: str
    latitude: float
    longitude: float
    availability: Availability = Field(..., description="Derived from archived_at and stock")
    archived_at: datetime | None
    created_at: datetime
    last_updated: datetime


# ===== FEEDBACK SCHEMAS =====


class UserFeedbackSubmit(InputModel):
    """Schema for user confirmation/correction feedback"""

    request_id: UUID
    is_correct: bool
    corrected_text: str | None = Field(None, max_length=MAX_MESSAGE_CHARS)

    model_config = ConfigDict(from_attributes=True)


class DispatcherFeedbackSubmit(InputModel):
    """Schema for dispatcher performance rating feedback"""

    request_id: UUID
    extraction_rating: int | None = Field(None, ge=1, le=5)
    matching_rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=MAX_FEEDBACK_COMMENT_CHARS)

    model_config = ConfigDict(from_attributes=True)
