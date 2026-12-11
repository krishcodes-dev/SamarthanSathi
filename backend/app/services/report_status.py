"""
Where a report stands, for its reporter (gameplan 8.2): used by the public status lookup and the
bots' /status alike.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, RequestStatus
from app.services.reference_codes import normalize


@dataclass(frozen=True)
class Standing:
    code: str  # the report's own code, never the original's
    status: RequestStatus  # never duplicate: a merged report shows its original's
    changed_at: datetime
    merged: bool


async def by_code(db: AsyncSession, typed: str) -> CrisisRequest | None:
    """The report with this code, read generously; None for an unknown or malformed one."""
    stored = normalize(typed)
    if stored is None:
        return None
    return await db.scalar(select(CrisisRequest).where(CrisisRequest.reference_code == stored))


async def standing(db: AsyncSession, report: CrisisRequest) -> Standing:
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
    return Standing(
        code=report.reference_code,
        status=shown.status,
        changed_at=changed_at or shown.created_at,
        merged=shown is not report,
    )
