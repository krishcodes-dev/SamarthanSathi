"""
API routes for crisis request management.

Thin layer that wires business logic services to HTTP endpoints.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.rate_limit import dispatch_limit, submit_limit
from app.models.crisis import CrisisRequest, DispatchLog, RequestStatus, Resource, ResourceType
from app.models.feedback import ReporterCorrection
from app.schemas.crisis import (
    CrisisRequestCreate,
    CrisisRequestQueueItem,
    CrisisRequestResponse,
    DispatchResponse,
    ResourceMatchResponse,
)
from app.services.matching import match_resources
from app.services.pipeline import InvalidMessage, analyze_submission
from app.utils.geo import haversine_distance
from app.utils.logger import log_dispatch, log_request_processing

router = APIRouter(prefix="/requests", tags=["Crisis Requests"])

DEFAULT_QUEUE_LIMIT = 50  # what the dashboard asks for: a screenful of the most urgent requests
MAX_QUEUE_LIMIT = 200  # caps the rows and JSON one call can return; page through anything bigger
DEFAULT_TOP_N = 3  # the dashboard shows three match cards
MAX_TOP_N = 20  # more than a dispatcher can compare; caps the scoring work per call


@router.post(
    "/submit",
    response_model=CrisisRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a new crisis request",
    description="Validates, extracts entities, scores urgency, and stores a crisis request",
    dependencies=[Depends(submit_limit)],
)
async def submit_crisis_request(
    request_data: CrisisRequestCreate, db: AsyncSession = Depends(get_db)
) -> CrisisRequestResponse:
    """
    Submit a new crisis request for processing.

    **Process:**
    1. Validate message (spam filtering, crisis indicators)
    2. Extract entities (need type, location, quantity, contact)
    3. Resolve location to coordinates
    4. Calculate urgency score (U1-U5)
    5. Apply the reporter's corrections, if any (ADR 0017)
    6. Store in database with structured outputs

    **Returns:** Complete crisis request with extraction and urgency analysis
    """
    raw_text = request_data.raw_text

    # 1-5. Validate, extract, resolve the location once, score, correct; off the event loop.
    try:
        submission = await run_in_threadpool(analyze_submission, raw_text, request_data.corrections)
    except InvalidMessage as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid crisis message: {e}"
        ) from e

    # 6. Store in database. The indexed columns copy values from the same objects as the JSON, so
    # matching uses the corrected values.
    extraction, urgency = submission.extraction, submission.urgency
    crisis_request = CrisisRequest(
        id=uuid.uuid4(),
        raw_text=raw_text,
        extraction=extraction.model_dump(exclude_none=True),
        urgency_analysis=urgency.model_dump(exclude_none=True),
        urgency_score=urgency.score,
        urgency_level=urgency.level,
        need_type=extraction.need_type,
        latitude=extraction.latitude,
        longitude=extraction.longitude,
        status=RequestStatus.NEW,
    )

    db.add(crisis_request)
    if submission.original is not None:
        original_extraction, original_urgency = submission.original
        db.add(
            ReporterCorrection(
                request=crisis_request,
                corrected=request_data.corrections.model_dump(mode="json", exclude_none=True),
                original_extraction=original_extraction.model_dump(exclude_none=True),
                original_urgency=original_urgency.model_dump(exclude_none=True),
            )
        )
    await db.commit()
    await db.refresh(crisis_request)

    # Audit Logging
    log_request_processing(
        request_id=str(crisis_request.id),
        need_type=extraction.need_type,
        urgency_level=urgency.level,
        message_length=len(raw_text),
    )

    return CrisisRequestResponse.model_validate(crisis_request)


@router.get(
    "/queue",
    response_model=list[CrisisRequestQueueItem],
    summary="Get crisis request queue",
    description="Retrieve all pending/in-progress requests, sorted by urgency",
)
async def get_crisis_queue(
    db: AsyncSession = Depends(get_db),
    status_filter: RequestStatus | None = None,
    limit: int = Query(DEFAULT_QUEUE_LIMIT, ge=1, le=MAX_QUEUE_LIMIT),
) -> list[CrisisRequestQueueItem]:
    """
    Get queue of crisis requests.

    **Sort order:** Urgency score (descending), then created_at (ascending)

    **Query params:**
    - status_filter: Optional filter by status (NEW, IN_PROGRESS, etc.)
    - limit: Max results (default: 50)
    """
    query = select(CrisisRequest)

    # Filter by status if provided
    if status_filter:
        query = query.where(CrisisRequest.status == status_filter)
    else:
        # Default: only active requests
        query = query.where(
            CrisisRequest.status.in_([RequestStatus.NEW, RequestStatus.IN_PROGRESS])
        )

    # Most urgent first; oldest first within the same score.
    query = query.order_by(
        CrisisRequest.urgency_score.desc(), CrisisRequest.created_at.asc()
    ).limit(limit)

    result = await db.execute(query)
    requests = result.scalars().all()

    return [CrisisRequestQueueItem.model_validate(r) for r in requests]


@router.get(
    "/{request_id}",
    response_model=CrisisRequestResponse,
    summary="Get crisis request by ID",
    description="Retrieve a specific crisis request with all analysis",
)
async def get_crisis_request(
    request_id: uuid.UUID, db: AsyncSession = Depends(get_db)
) -> CrisisRequestResponse:
    """
    Retrieve a specific crisis request by ID.

    **Returns:** Complete crisis request with extraction and urgency data
    """
    result = await db.execute(select(CrisisRequest).where(CrisisRequest.id == request_id))
    crisis_request = result.scalar_one_or_none()

    if not crisis_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )

    return CrisisRequestResponse.model_validate(crisis_request)


@router.get(
    "/{request_id}/matches",
    response_model=list[ResourceMatchResponse],
    summary="Get resource matches for a request",
    description="Find top matching resources for a crisis request",
)
async def get_resource_matches(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    top_n: int = Query(DEFAULT_TOP_N, ge=1, le=MAX_TOP_N),
) -> list[ResourceMatchResponse]:
    """
    Get matched resources for a crisis request.

    **Matching algorithm:**
    - Urgency-aware distance weighting
    - Quantity match scoring
    - Partial fulfillment detection

    **Query params:**
    - top_n: Number of matches to return (default: 3)
    """
    # 1. Get crisis request
    result = await db.execute(select(CrisisRequest).where(CrisisRequest.id == request_id))
    crisis_request = result.scalar_one_or_none()

    if not crisis_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )

    # 2. Need type and coordinates come from the indexed columns (ADR 0003), not the JSON.
    if (
        crisis_request.need_type is None
        or crisis_request.latitude is None
        or crisis_request.longitude is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request has no need type or no coordinates to match on",
        )

    # 3. Resources of the requested type; a need type with no resource type has no matches.
    try:
        resource_type = ResourceType(crisis_request.need_type)
    except ValueError:
        return []
    resource_result = await db.execute(
        select(Resource).where(Resource.resource_type == resource_type)
    )
    available_resources = list(resource_result.scalars().all())

    # 4-5. Score and rank. The requested quantity only lives in the extraction JSON.
    matches = match_resources(
        request_lat=crisis_request.latitude,
        request_lng=crisis_request.longitude,
        need_type=crisis_request.need_type,
        request_qty=(crisis_request.extraction or {}).get("quantity"),
        urgency_level=crisis_request.urgency_level,
        available_resources=available_resources,
        top_n=top_n,
    )

    # 6. Convert to response model
    return [
        ResourceMatchResponse(
            resource_id=m["resource_id"],
            provider_name=m["provider_name"],
            resource_type=m["resource_type"],
            quantity_available=m["quantity_available"],
            location_name=m["location_name"],
            distance_km=m["distance_km"],
            match_score=m["match_score"],
            is_partial_fulfillment=m["is_partial_fulfillment"],
            fulfillment_ratio=m["fulfillment_ratio"],
            reasoning=m["reasoning"],
        )
        for m in matches
    ]


@router.post(
    "/{request_id}/dispatch/{resource_id}",
    response_model=DispatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Dispatch a resource to a request",
    description="Create a dispatch log and update request/resource statuses",
    dependencies=[Depends(dispatch_limit)],
)
async def dispatch_resource(
    request_id: uuid.UUID,
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    quantity: int | None = Query(None, gt=0),
    notes: str | None = None,
) -> DispatchResponse:
    """
    Dispatch a resource to a crisis request.

    **Process:**
    1. Validate request and resource exist
    2. Create dispatch log
    3. Update request status to IN_PROGRESS/RESOLVED
    4. Decrement resource quantity

    **Query params:**
    - quantity: Amount to dispatch (defaults to request quantity or 1)
    - notes: Optional dispatch notes
    """
    # 1. Get crisis request
    request_result = await db.execute(select(CrisisRequest).where(CrisisRequest.id == request_id))
    crisis_request = request_result.scalar_one_or_none()

    if not crisis_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )

    # 2. Default to the requested quantity; a missing or zero extraction means one unit.
    if quantity is None:
        quantity = (crisis_request.extraction or {}).get("quantity") or 1

    # 3. Get resource with row-level lock to prevent race conditions
    resource_result = await db.execute(
        select(Resource)
        .where(Resource.id == resource_id)
        .where(Resource.quantity_available >= quantity)  # Pre-check quantity
        .with_for_update()  # Lock row until transaction commits
    )
    resource = resource_result.scalar_one_or_none()

    if not resource:
        # The locked SELECT found nothing: either the resource doesn't exist, or it has too little
        # stock. A plain read tells them apart; it decides only the status code, never the stock.
        exists = await db.scalar(select(Resource.id).where(Resource.id == resource_id))
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Resource {resource_id} not found"
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Resource {resource_id} has fewer than {quantity} units available",
        )

    # 4. Create dispatch log
    dispatch_log = DispatchLog(
        id=uuid.uuid4(),
        request_id=request_id,
        resource_id=resource_id,
        dispatched_quantity=quantity,
        notes=notes,
    )

    # 5. Update resource quantity
    resource.quantity_available -= quantity

    # 6. Update request status
    if crisis_request.status == RequestStatus.NEW:
        crisis_request.status = RequestStatus.IN_PROGRESS

    # Commit all changes
    db.add(dispatch_log)
    await db.commit()
    await db.refresh(dispatch_log)

    has_coordinates = crisis_request.latitude is not None and crisis_request.longitude is not None
    log_dispatch(
        request_id=str(request_id),
        resource_id=str(resource_id),
        quantity=quantity,
        distance_km=haversine_distance(
            crisis_request.latitude, crisis_request.longitude, resource.latitude, resource.longitude
        )
        if has_coordinates
        else None,
    )

    return DispatchResponse(
        dispatch_id=dispatch_log.id,
        request_id=request_id,
        resource_id=resource_id,
        quantity_dispatched=quantity,
        resource_provider=resource.provider_name,
        dispatched_at=dispatch_log.dispatched_at,
        notes=notes,
        message=f"Dispatched {quantity} units from {resource.provider_name}",
    )
