"""GET /audit: every audit event, newest first, for admins (gameplan 7.5)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import require_admin
from app.api.routes.resources import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT
from app.core.database import get_db
from app.models.audit import AuditEvent
from app.schemas.crisis import AuditLogItem
from app.services.audit import EntityType, audit_items
from app.services.auth import Principal

router = APIRouter(tags=["Audit"])


@router.get(
    "/audit",
    response_model=list[AuditLogItem],
    summary="Every audit event, newest first (admins)",
    description="Keyset paging: pass the smallest id you got as before_id for the next, older "
    "page. entity_type keeps one kind of subject.",
)
async def list_audit_events(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_admin),
    entity_type: EntityType | None = None,
    before_id: int | None = Query(None, ge=1, description="Only events with a smaller id"),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[AuditLogItem]:
    conditions = []
    if entity_type is not None:
        conditions.append(AuditEvent.entity_type == entity_type)  # ix_audit_events_type_id
    if before_id is not None:
        conditions.append(AuditEvent.id < before_id)
    return await audit_items(db, *conditions, limit=limit)
