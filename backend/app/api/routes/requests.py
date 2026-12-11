"""
API routes for crisis request management.

Thin layer that wires business logic services to HTTP endpoints.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public, require_dispatcher
from app.api.routes.resources import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT
from app.core.database import get_db
from app.core.rate_limit import dispatch_limit, quantity_limit, status_limit, submit_limit
from app.models.crisis import (
    Channel,
    CrisisRequest,
    DispatchLog,
    OutboundMessage,
    Provider,
    RequestStatus,
    Resource,
    ResourceType,
)
from app.schemas.crisis import (
    AuditEventItem,
    AuditLogItem,
    CrisisRequestCreate,
    CrisisRequestQueueItem,
    CrisisRequestResponse,
    DispatchLogItem,
    DispatchResponse,
    OutboundMessageItem,
    QuantityCorrection,
    RequestMatchesResponse,
    ResourceMatchResponse,
    StatusChange,
)
from app.services.audit import entity_events
from app.services.auth import Principal
from app.services.intake import InboundText, MessageConflict, intake
from app.services.lifecycle import (
    DISPATCHABLE,
    Cause,
    TransitionInvalid,
    TransitionRefused,
    advance_after_dispatch,
    audit_event,
    change_status,
    fulfil_if_met,
)
from app.services.live import EventKind, announce
from app.services.matching import match_resources
from app.services.pipeline import InvalidMessage
from app.services.reference_codes import normalize
from app.utils.geo import haversine_distance
from app.utils.logger import log_dispatch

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
    description=(
        "The web channel's intake (ADR 0030). 201 when this call created the request; 200 with the "
        "same body when its client_message_id was already taken; 409 when that id came with "
        "another text. Phone numbers in the response are masked (ADR 0031)."
    ),
    responses={
        status.HTTP_200_OK: {
            "model": CrisisRequestResponse,
            "description": "This client_message_id was already taken: the request it made",
        },
        status.HTTP_409_CONFLICT: {
            "description": "This client_message_id was already taken with a different text"
        },
    },
    dependencies=[Depends(submit_limit)],
)
async def submit_crisis_request(
    request_data: CrisisRequestCreate,
    response: Response,
    db: AsyncSession = Depends(get_db),
    caller: Principal | None = Depends(public),
) -> CrisisRequestResponse:
    """Validate, extract, resolve the place, score, apply the reporter's corrections (ADR 0017),
    then store the request with its reference code: all in services/intake.py."""
    # Without an id from the form, a fresh one: no idempotency, as before Phase 8.
    message_id = request_data.client_message_id or uuid.uuid4()
    message = InboundText(
        channel=Channel.WEB,
        external_id=str(message_id),
        sender=None,
        text=request_data.raw_text,
        corrections=request_data.corrections,
    )
    try:
        crisis_request, created = await intake(db, message)
    except InvalidMessage as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid crisis message: {e}"
        ) from e
    except MessageConflict as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    if not created:
        response.status_code = status.HTTP_200_OK

    # A reporter gets no actions; a dispatcher reporting from the dashboard gets theirs.
    return CrisisRequestResponse.for_caller(crisis_request, caller.role if caller else None)


async def get_request_or_404(db: AsyncSession, request_id: uuid.UUID) -> CrisisRequest:
    """A plain read, for routes that don't change the request."""
    crisis_request = await db.scalar(select(CrisisRequest).where(CrisisRequest.id == request_id))
    if crisis_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )
    return crisis_request


async def lock_request(db: AsyncSession, request_id: uuid.UUID) -> CrisisRequest | None:
    """Every change to a request starts here (ADR 0024): its row is locked until the commit.

    FOR NO KEY UPDATE, not FOR UPDATE: it still blocks every other change to the row, but not the
    foreign-key checks of rows that point at it (dispatch logs, feedback, a duplicate_of), so
    those never wait on it. populate_existing: after waiting for the lock, use the row as the
    other transaction left it, not a copy this session already held.
    """
    return await db.scalar(
        select(CrisisRequest)
        .where(CrisisRequest.id == request_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )


async def lock_request_or_404(db: AsyncSession, request_id: uuid.UUID) -> CrisisRequest:
    crisis_request = await lock_request(db, request_id)
    if crisis_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )
    return crisis_request


def ensure_open(crisis_request: CrisisRequest, action: str) -> None:
    """409 unless the request is NEW or IN_PROGRESS: nothing is sent to a finished request."""
    if crisis_request.status not in DISPATCHABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Request {crisis_request.id} is {crisis_request.status.value}: "
                f"{action} needs a new or in-progress request"
            ),
        )


def quantities(crisis_request: CrisisRequest) -> dict[str, int | None]:
    return {
        "requested_quantity": crisis_request.requested_quantity,
        "fulfilled_quantity": crisis_request.fulfilled_quantity,
        "remaining_quantity": crisis_request.remaining_quantity,
    }


@router.get(
    "/queue",
    response_model=list[CrisisRequestQueueItem],
    summary="Get crisis request queue",
    description="Retrieve all pending/in-progress requests, sorted by urgency",
)
async def get_crisis_queue(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    status_filter: RequestStatus | None = None,
    limit: int = Query(DEFAULT_QUEUE_LIMIT, ge=1, le=MAX_QUEUE_LIMIT),
) -> list[CrisisRequestQueueItem]:
    """
    Get queue of crisis requests.

    **Sort order:** Urgency score (descending), then created_at (ascending)

    **Query params:**
    - status_filter: Optional filter by status (e.g. fulfilled)
    - limit: Max results (default: 50)

    Filters, sort and the quantities come from real columns only (ADR 0003); the two JSON
    payloads are returned for display, never read.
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
    "/by-code/{code}",
    response_model=CrisisRequestResponse,
    summary="Find a request by its reference code",
    description="Any case, with or without the dash; I and L read as 1, O as 0. 404 if none",
)
async def find_by_code(
    code: str,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_dispatcher),
) -> CrisisRequestResponse:
    stored = normalize(code)
    crisis_request = stored and await db.scalar(
        select(CrisisRequest).where(CrisisRequest.reference_code == stored)
    )
    if not crisis_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"No request has the code {code!r}"
        )
    return CrisisRequestResponse.for_caller(crisis_request, caller.role)


@router.get(
    "/{request_id}",
    response_model=CrisisRequestResponse,
    summary="Get crisis request by ID",
    description="Retrieve a specific crisis request with all analysis",
)
async def get_crisis_request(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_dispatcher),
) -> CrisisRequestResponse:
    """
    Retrieve a specific crisis request by ID.

    **Returns:** Complete crisis request with extraction and urgency data
    """
    return CrisisRequestResponse.for_caller(await get_request_or_404(db, request_id), caller.role)


@router.get(
    "/{request_id}/dispatches",
    response_model=list[DispatchLogItem],
    summary="A request's dispatch history",
    description="Every dispatch to this request, oldest first",
)
async def get_dispatch_history(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
) -> list[DispatchLogItem]:
    await get_request_or_404(db, request_id)
    rows = await db.execute(
        select(DispatchLog, Provider.name)
        .join(Resource, DispatchLog.resource_id == Resource.id)
        .join(Provider, Resource.provider_id == Provider.id)
        .where(DispatchLog.request_id == request_id)
        .order_by(DispatchLog.dispatched_at, DispatchLog.id)
    )
    return [
        DispatchLogItem(
            dispatch_id=log.id,
            resource_id=log.resource_id,
            resource_provider=provider,
            quantity_dispatched=log.dispatched_quantity,
            dispatched_at=log.dispatched_at,
            notes=log.notes,
        )
        for log, provider in rows
    ]


@router.get(
    "/{request_id}/events",
    response_model=list[AuditEventItem],
    summary="A request's audit events",
    description="Dispatches, status changes and quantity corrections, newest first",
)
async def get_request_events(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[AuditLogItem]:
    await get_request_or_404(db, request_id)
    return await entity_events(db, "request", request_id, limit)


@router.get(
    "/{request_id}/messages",
    response_model=list[OutboundMessageItem],
    summary="The messages sent to a request's reporter",
    description=(
        "Acknowledgement and status messages on the reporter's channel (none for the web), "
        "newest first: kind, when, and whether each was sent. Never the recipient."
    ),
)
async def get_request_messages(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
) -> list[OutboundMessageItem]:
    await get_request_or_404(db, request_id)
    rows = await db.scalars(
        select(OutboundMessage)
        .where(OutboundMessage.request_id == request_id)
        .order_by(OutboundMessage.created_at.desc(), OutboundMessage.id.desc())
    )
    return [OutboundMessageItem.model_validate(row) for row in rows]


@router.get(
    "/{request_id}/matches",
    response_model=RequestMatchesResponse,
    summary="Get resource matches for a request",
    description="Find top matching resources for a request's remaining need",
)
async def get_resource_matches(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    top_n: int = Query(DEFAULT_TOP_N, ge=1, le=MAX_TOP_N),
) -> RequestMatchesResponse:
    """
    Get matched resources for a crisis request.

    **Matching algorithm:**
    - Urgency-aware distance weighting
    - Quantity match scoring against the remaining need (requested - fulfilled)
    - Partial fulfillment detection

    **Query params:**
    - top_n: Number of matches to return (default: 3)
    """
    crisis_request = await get_request_or_404(db, request_id)
    ensure_open(crisis_request, "matching")

    # Need type and coordinates come from the indexed columns (ADR 0003), not the JSON.
    if (
        crisis_request.need_type is None
        or crisis_request.latitude is None
        or crisis_request.longitude is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request has no need type or no coordinates to match on",
        )

    # Resources of the requested type; a need type with no resource type has no matches.
    try:
        resource_type = ResourceType(crisis_request.need_type)
    except ValueError:
        return RequestMatchesResponse(**quantities(crisis_request), matches=[])
    # Only what can be dispatched, filtered here in SQL (ix_resources_matchable serves it).
    resource_result = await db.execute(
        select(Resource)
        .where(Resource.resource_type == resource_type)
        .where(Resource.archived_at.is_(None))
        .where(Resource.quantity_available > 0)
    )

    matches = match_resources(
        request_lat=crisis_request.latitude,
        request_lng=crisis_request.longitude,
        need_type=crisis_request.need_type,
        request_qty=crisis_request.remaining_quantity,
        urgency_level=crisis_request.urgency_level,
        available_resources=list(resource_result.scalars().all()),
        top_n=top_n,
    )
    return RequestMatchesResponse(
        **quantities(crisis_request), matches=[ResourceMatchResponse(**m) for m in matches]
    )


@router.post(
    "/{request_id}/dispatch/{resource_id}",
    response_model=DispatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Dispatch a resource to a request",
    description="Send units of a resource: logs the dispatch, updates stock, fulfilled and status",
    dependencies=[Depends(dispatch_limit)],
)
async def dispatch_resource(
    request_id: uuid.UUID,
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_dispatcher),
    quantity: int | None = Query(None, gt=0),
    notes: str | None = None,
) -> DispatchResponse:
    """
    Dispatch a resource to a crisis request, in one transaction.

    **Lock order (ADR 0024):** the request row first, then the resource row, always. Two
    dispatches can then never each hold a lock the other is waiting for.

    **Query params:**
    - quantity: Amount to dispatch (default: the remaining need, or 1 when it is unknown). It may
      exceed the remaining need: the dispatcher may know more than the extraction.
    - notes: Optional dispatch notes
    """
    # 1. Lock the request; only an open one takes dispatches.
    crisis_request = await lock_request_or_404(db, request_id)
    ensure_open(crisis_request, "dispatch")
    if quantity is None:
        quantity = crisis_request.remaining_quantity or 1

    # 2. Lock the resource, only if it isn't archived and has the stock (D4: a waiting dispatch
    # re-checks the predicate against the committed row, so stock never goes below zero and an
    # archive that commits first wins).
    resource = await db.scalar(
        select(Resource)
        .where(Resource.id == resource_id)
        .where(Resource.archived_at.is_(None))
        .where(Resource.quantity_available >= quantity)
        .with_for_update()
    )
    if not resource:
        # The locked SELECT found nothing: the resource doesn't exist, is archived, or has too
        # little stock. A plain read tells them apart; it decides only the status code.
        found = (
            await db.execute(select(Resource.archived_at).where(Resource.id == resource_id))
        ).first()
        if found is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Resource {resource_id} not found"
            )
        if found.archived_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Resource {resource_id} is archived: restore it before dispatching",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Resource {resource_id} has fewer than {quantity} units available",
        )

    # 3. Both rows are locked: update them, log the dispatch, move the status, audit it all.
    dispatch_log = DispatchLog(
        id=uuid.uuid4(),
        request_id=request_id,
        resource_id=resource_id,
        dispatched_quantity=quantity,
        notes=notes,
    )
    before = {
        "fulfilled_quantity": crisis_request.fulfilled_quantity,
        "resource_stock": resource.quantity_available,
    }
    resource.quantity_available -= quantity
    crisis_request.fulfilled_quantity += quantity
    after = {
        "fulfilled_quantity": crisis_request.fulfilled_quantity,
        "resource_stock": resource.quantity_available,
        "dispatch_id": str(dispatch_log.id),
        "resource_id": str(resource_id),
        "quantity": quantity,
    }
    db.add(dispatch_log)
    dispatched = audit_event("dispatched", request_id, before, after, actor=caller.id)
    db.add(dispatched)
    await db.flush()  # gives the event its id, which the automatic status events name as cause
    db.add_all(advance_after_dispatch(crisis_request, dispatched.id, caller.id))
    announce(db, EventKind.REQUEST_CHANGED, request_id)
    announce(db, EventKind.RESOURCE_CHANGED, resource_id)  # its stock went down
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
        **quantities(crisis_request),
        dispatch_id=dispatch_log.id,
        request_id=request_id,
        resource_id=resource_id,
        quantity_dispatched=quantity,
        resource_provider=resource.provider_name,
        dispatched_at=dispatch_log.dispatched_at,
        notes=notes,
        message=f"Dispatched {quantity} units from {resource.provider_name}",
        request_status=crisis_request.status,
    )


@router.post(
    "/{request_id}/status",
    response_model=CrisisRequestResponse,
    summary="Change a request's status",
    description=(
        "A dispatcher's status change: fulfilled (only when no quantity is known), closed, "
        "cancelled (with a reason) or duplicate (with duplicate_of). See docs/api.md for the table."
    ),
    dependencies=[Depends(status_limit)],
)
async def change_request_status(
    request_id: uuid.UUID,
    change: StatusChange,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_dispatcher),
) -> CrisisRequestResponse:
    # Marking a duplicate reads a second request, which must not change meanwhile: lock both,
    # lower id first, so two of these on the same pair can't each hold one and wait for the
    # other (ADR 0024).
    target_id = change.duplicate_of
    if change.status is not RequestStatus.DUPLICATE or target_id in (None, request_id):
        target_id = None
    locked: dict[uuid.UUID, CrisisRequest | None] = {}
    for row_id in sorted({request_id, target_id} - {None}):
        locked[row_id] = await lock_request(db, row_id)
    crisis_request = locked[request_id]
    if crisis_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )
    try:
        event = change_status(
            crisis_request,
            change.status,
            manual=True,
            reason=change.reason,
            duplicate_of=change.duplicate_of,
            actor=caller.id,
        )
    except TransitionRefused as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except TransitionInvalid as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
    if target_id is not None:
        # Raising rolls the status change back (get_db).
        original = locked[target_id]
        if original is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"duplicate_of: crisis request {target_id} not found",
            )
        if original.status is RequestStatus.DUPLICATE:
            # Otherwise A -> B then B -> A would leave both out of the queue. With this rule a
            # target is never a duplicate, so no chain of duplicates can loop.
            repeated = original.duplicate_of
            advice = (
                "this request is the one it repeats"
                if repeated == request_id
                else f"mark this one as a duplicate of {repeated}"
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"duplicate_of: crisis request {target_id} is a duplicate of {repeated}; "
                    f"{advice}"
                ),
            )
    db.add(event)
    announce(db, EventKind.REQUEST_CHANGED, crisis_request.id)
    await db.commit()
    await db.refresh(crisis_request)
    return CrisisRequestResponse.for_caller(crisis_request, caller.role)


@router.post(
    "/{request_id}/quantity",
    response_model=CrisisRequestResponse,
    summary="Correct how many units a request needs",
    description=(
        "Only while the request is new or in progress. Setting it at or below what was already "
        "sent makes an in-progress request fulfilled."
    ),
    dependencies=[Depends(quantity_limit)],
)
async def correct_quantity(
    request_id: uuid.UUID,
    body: QuantityCorrection,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_dispatcher),
) -> CrisisRequestResponse:
    # The same lock as a dispatch (ADR 0024): fulfilled_quantity can't move under this check.
    crisis_request = await lock_request_or_404(db, request_id)
    ensure_open(crisis_request, "a quantity correction")
    before = {"requested_quantity": crisis_request.requested_quantity}
    crisis_request.requested_quantity = body.requested_quantity
    after: dict = {"requested_quantity": body.requested_quantity}
    if body.reason:
        after["reason"] = body.reason
    corrected = audit_event("quantity_corrected", request_id, before, after, actor=caller.id)
    db.add(corrected)
    await db.flush()  # gives the event its id, which an automatic fulfil names as cause
    db.add_all(fulfil_if_met(crisis_request, Cause.QUANTITY_CORRECTION, corrected.id, caller.id))
    announce(db, EventKind.REQUEST_CHANGED, request_id)
    await db.commit()
    await db.refresh(crisis_request)
    return CrisisRequestResponse.for_caller(crisis_request, caller.role)
