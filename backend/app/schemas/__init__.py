"""Pydantic schemas package."""

from app.schemas.crisis import (
    # Crisis requests
    CrisisRequestCreate,
    CrisisRequestResponse,
    # Dispatch logs
    DispatchLogCreate,
    DispatchLogResponse,
    # Entity extraction
    EntityExtraction,
    # Utility
    HealthCheckResponse,
    MessageResponse,
    # Resources
    ResourceCreate,
    # Resource matching
    ResourceMatch,
    ResourceMatchList,
    ResourceResponse,
    ResourceUpdate,
    UrgencyAnalysis,
)

__all__ = [
    # Entity extraction
    "EntityExtraction",
    "UrgencyAnalysis",
    # Crisis requests
    "CrisisRequestCreate",
    "CrisisRequestResponse",
    # Resources
    "ResourceCreate",
    "ResourceUpdate",
    "ResourceResponse",
    # Resource matching
    "ResourceMatch",
    "ResourceMatchList",
    # Dispatch logs
    "DispatchLogCreate",
    "DispatchLogResponse",
    # Utility
    "HealthCheckResponse",
    "MessageResponse",
]
