"""The public status lookup (gameplan 8.2): a reporter's code gives where their report stands, and
nothing else (no text, place, need or phone number)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public
from app.core.database import get_db
from app.core.rate_limit import lookup_limit
from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, RequestStatus
from app.schemas.crisis import StatusLookupResponse
from app.services.reference_codes import normalize

router = APIRouter(tags=["Status"])

# One answer for a malformed code and an unknown one, so the 404 tells a guesser nothing.
NOT_FOUND = "No report has this code. Check it and try again."


@router.get(
    "/status/{code}",
    response_model=StatusLookupResponse,
    summary="Where a report stands, by its reference code",
    description=(
        "Public, 30 a minute per IP. Any case, with or without the dash; I and L read as 1, O as "
        "0. A duplicate shows the status of the report it repeats, marked merged. 404 for an "
        "unknown or malformed code."
    ),
    responses={status.HTTP_404_NOT_FOUND: {"description": NOT_FOUND}},
    dependencies=[Depends(public), Depends(lookup_limit)],
)
async def look_up_status(code: str, db: AsyncSession = Depends(get_db)) -> StatusLookupResponse:
    stored = normalize(code)
    report = stored and await db.scalar(
        select(CrisisRequest).where(CrisisRequest.reference_code == stored)
    )
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    # A duplicate's original is never itself a duplicate (the status route refuses that), so one
    # step reaches a real status. Its code isn't shown: it belongs to another reporter.
    shown = report
    if report.status is RequestStatus.DUPLICATE and report.duplicate_of is not None:
        shown = await db.get(CrisisRequest, report.duplicate_of) or report
    # Every status change, manual or automatic, writes a status_changed event (lifecycle.py).
    changed_at = await db.scalar(
        select(func.max(AuditEvent.occurred_at))
        .where(AuditEvent.entity_type == "request")
        .where(AuditEvent.entity_id == shown.id)
        .where(AuditEvent.action == "status_changed")
    )
    return StatusLookupResponse(
        code=report.reference_code,
        status=shown.status,
        status_changed_at=changed_at or shown.created_at,
        merged=shown is not report,
    )
