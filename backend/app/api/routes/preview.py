"""Preview: run the analysis without storing anything, so the reporter can confirm it."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool

from app.api.policies import public
from app.core.rate_limit import preview_limit
from app.schemas.crisis import (
    CrisisMessage,
    RequestPreviewResponse,
)
from app.services.pipeline import InvalidMessage, analyze_message

router = APIRouter(tags=["Crisis Requests"])


@router.post(
    "/requests/preview",
    response_model=RequestPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview a crisis request",
    description="Analyze text without storing. Used for user confirmation.",
    dependencies=[Depends(public), Depends(preview_limit)],
)
async def preview_crisis_request(
    request_data: CrisisMessage,
) -> RequestPreviewResponse:
    """Validate, extract, geocode and score the message. Nothing is written."""
    try:
        extraction, urgency = await run_in_threadpool(analyze_message, request_data.raw_text)
    except InvalidMessage as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid crisis message: {e}"
        ) from e

    return RequestPreviewResponse(
        preview_id=str(uuid.uuid4()),  # Temporary ID for frontend correlation
        raw_text=request_data.raw_text,
        extraction=extraction,
        urgency_analysis=urgency,
        flags=extraction.flags or [],
    )
