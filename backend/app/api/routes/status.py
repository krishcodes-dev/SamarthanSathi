"""The public status lookup (gameplan 8.2): a reporter's code gives where their report stands, and
nothing else (no text, place, need or phone number)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public
from app.core.database import get_db
from app.core.rate_limit import lookup_limit
from app.schemas.crisis import StatusLookupResponse
from app.services import report_status
from app.services.reporter_messages import MERGED_NOTE, NOT_FOUND, STATUS_SENTENCE

router = APIRouter(tags=["Status"])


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
    report = await report_status.by_code(db, code)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    found = await report_status.standing(db, report)
    return StatusLookupResponse(
        code=found.code,
        status=found.status,
        status_changed_at=found.changed_at,
        merged=found.merged,
        sentence=STATUS_SENTENCE[found.status],
        merged_note=MERGED_NOTE if found.merged else None,
    )
