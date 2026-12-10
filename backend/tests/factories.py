"""Factories that insert rows with sensible defaults. Override any column by keyword."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crisis import (
    AvailabilityStatus,
    CrisisRequest,
    RequestStatus,
    Resource,
    ResourceType,
)

# Bandra Station, a landmark in the local table (no geocoding needed).
BANDRA = (19.0544, 72.8419)


def build_resource(**overrides: Any) -> Resource:
    values: dict[str, Any] = {
        "resource_type": ResourceType.MEDICAL,
        "provider_name": "Test Hospital",
        "quantity_available": 10,
        "latitude": BANDRA[0],
        "longitude": BANDRA[1],
        "location_name": "Bandra Station",
        "availability_status": AvailabilityStatus.AVAILABLE,
    }
    values.update(overrides)
    return Resource(**values)


def build_request(**overrides: Any) -> CrisisRequest:
    """A request as submit would store it: the JSON payloads and the copied indexed columns."""
    need_type = overrides.pop("need_type", "medical")
    quantity = overrides.pop("quantity", 3)
    lat, lng = overrides.pop("coords", BANDRA)
    level = overrides.pop("urgency_level", "U2 - High")
    score = overrides.pop("urgency_score", 70)
    extraction = {"need_type": need_type, "latitude": lat, "longitude": lng}
    if quantity is not None:
        extraction["quantity"] = quantity
    values: dict[str, Any] = {
        "raw_text": "Test request text",
        "extraction": extraction,
        "urgency_analysis": {"score": score, "level": level, "reasoning": [], "confidence": 1.0},
        "urgency_score": score,
        "urgency_level": level,
        "need_type": need_type,
        "latitude": lat,
        "longitude": lng,
        # As submit stores it: the extraction's quantity when it is a real need, else null.
        "requested_quantity": quantity or None,
        "status": RequestStatus.NEW,
    }
    values.update(overrides)
    return CrisisRequest(**values)


async def create_resource(session: AsyncSession, **overrides: Any) -> Resource:
    resource = build_resource(**overrides)
    session.add(resource)
    # Commit releases the SAVEPOINT only, so a route's rollback can't discard this row.
    await session.commit()
    return resource


async def create_request(session: AsyncSession, **overrides: Any) -> CrisisRequest:
    request = build_request(**overrides)
    session.add(request)
    # Commit releases the SAVEPOINT only, so a route's rollback can't discard this row.
    await session.commit()
    return request
