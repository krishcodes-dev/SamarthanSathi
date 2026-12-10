"""Feedback on a stored request: the reporter's confirmation and the dispatcher's ratings."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public, require_dispatcher
from app.core.database import get_db
from app.core.rate_limit import feedback_limit
from app.models.crisis import CrisisRequest
from app.models.feedback import DispatcherFeedback, UserFeedback
from app.schemas.crisis import DispatcherFeedbackSubmit, UserFeedbackSubmit

# Both feedback routes count against one per-IP budget.
router = APIRouter(prefix="/feedback", tags=["Feedback"], dependencies=[Depends(feedback_limit)])


async def _require_request(db: AsyncSession, request_id: uuid.UUID) -> None:
    if await db.get(CrisisRequest, request_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Crisis request {request_id} not found"
        )


@router.post(
    "/user",
    status_code=status.HTTP_201_CREATED,
    summary="Submit user confirmation/correction",
    description="Captures feedback on extraction accuracy from the reporter.",
    dependencies=[Depends(public)],
)
async def submit_user_feedback(
    feedback_data: UserFeedbackSubmit, db: AsyncSession = Depends(get_db)
) -> dict[str, bool]:
    await _require_request(db, feedback_data.request_id)
    db.add(
        UserFeedback(
            id=uuid.uuid4(),
            request_id=feedback_data.request_id,
            is_correct=feedback_data.is_correct,
            corrected_text=feedback_data.corrected_text,
        )
    )
    await db.commit()
    return {"success": True}


@router.post(
    "/dispatcher",
    status_code=status.HTTP_201_CREATED,
    summary="Submit dispatcher performance ratings",
    description="Captures detailed ratings on extraction and matching quality.",
    dependencies=[Depends(require_dispatcher)],
)
async def submit_dispatcher_feedback(
    feedback_data: DispatcherFeedbackSubmit, db: AsyncSession = Depends(get_db)
) -> dict[str, bool]:
    await _require_request(db, feedback_data.request_id)
    db.add(
        DispatcherFeedback(
            id=uuid.uuid4(),
            request_id=feedback_data.request_id,
            extraction_rating=feedback_data.extraction_rating,
            matching_rating=feedback_data.matching_rating,
            comment=feedback_data.comment,
        )
    )
    await db.commit()
    return {"success": True}
