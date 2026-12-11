"""Resources (gameplan 6.4, ADR 0026): list, create, edit, stock changes, archive and restore.

Availability is derived, never written. Stock moves only by a signed change with a reason, under
the resource's row lock, as dispatch does. Nothing is deleted: archive instead.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import require_admin, require_dispatcher
from app.core.database import get_db
from app.core.rate_limit import admin_limit, stock_limit
from app.models.crisis import CrisisRequest, DispatchLog, Provider, Resource, ResourceType
from app.schemas.crisis import (
    AuditEventItem,
    AuditLogItem,
    ResourceCreate,
    ResourceDispatchItem,
    ResourceResponse,
    ResourceUpdate,
    StockChange,
)
from app.services.audit import entity_events, request_label
from app.services.auth import Principal
from app.services.lifecycle import audit_event
from app.services.live import EventKind, announce

router = APIRouter(prefix="/resources", tags=["Resources"])

# A screenful for the admin lists: the demo holds 33 resources and a day's rate-limited creates.
DEFAULT_LIST_LIMIT = 100
# Caps the rows and JSON one call returns: admin creates aren't capped until the nightly reset.
MAX_LIST_LIMIT = 500

# The fields a create or edit can set, as the audit records them.
DESCRIPTIVE = ("provider_id", "location_name", "latitude", "longitude")


def not_found(resource_id: uuid.UUID) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"Resource {resource_id} not found"
    )


def snapshot(resource: Resource, fields: tuple[str, ...]) -> dict[str, Any]:
    """JSON-ready values of some fields, for an audit event."""
    values = {f: getattr(resource, f) for f in fields}
    return {f: str(v) if isinstance(v, uuid.UUID) else v for f, v in values.items()}


async def lock_resource(db: AsyncSession, resource_id: uuid.UUID) -> Resource:
    """Every change to a resource locks its row first, FOR UPDATE like dispatch (ADR 0024): no
    path locks a resource and then a request, so this never deadlocks with a dispatch."""
    resource = await db.scalar(
        select(Resource)
        .where(Resource.id == resource_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if resource is None:
        raise not_found(resource_id)
    return resource


async def provider_or_422(db: AsyncSession, provider_id: uuid.UUID) -> Provider:
    provider = await db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"provider_id: provider {provider_id} not found",
        )
    return provider


async def saved(db: AsyncSession, resource: Resource) -> ResourceResponse:
    """Commit a resource change (create, edit, stock, archive, restore); tell the live streams."""
    await db.flush()  # a new resource gets its id here
    announce(db, EventKind.RESOURCE_CHANGED, resource.id)
    await db.commit()
    await db.refresh(resource)  # last_updated is set by the database
    return ResourceResponse.model_validate(resource)


@router.get("", response_model=list[ResourceResponse], summary="List resources")
async def list_resources(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    resource_type: ResourceType | None = None,
    include_archived: bool = Query(False, description="Also list archived resources"),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[Resource]:
    query = select(Resource).order_by(
        Resource.resource_type, func.lower(Resource.location_name), Resource.id
    )
    if resource_type is not None:
        query = query.where(Resource.resource_type == resource_type)
    if not include_archived:
        query = query.where(Resource.archived_at.is_(None))
    return list(await db.scalars(query.limit(limit)))


@router.get("/{resource_id}", response_model=ResourceResponse, summary="Get a resource")
async def get_resource(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
) -> Resource:
    return await resource_or_404(db, resource_id)


async def resource_or_404(db: AsyncSession, resource_id: uuid.UUID) -> Resource:
    """A plain read; archived resources included."""
    resource = await db.get(Resource, resource_id)
    if resource is None:
        raise not_found(resource_id)
    return resource


@router.get(
    "/{resource_id}/dispatches",
    response_model=list[ResourceDispatchItem],
    summary="A resource's dispatch history",
    description="Every dispatch from this resource, newest first, with the request it went to",
)
async def get_resource_dispatches(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[ResourceDispatchItem]:
    await resource_or_404(db, resource_id)
    rows = await db.execute(
        select(DispatchLog, CrisisRequest.need_type, CrisisRequest.extraction["location"].astext)
        .join(CrisisRequest, DispatchLog.request_id == CrisisRequest.id)
        .where(DispatchLog.resource_id == resource_id)
        .order_by(DispatchLog.dispatched_at.desc(), DispatchLog.id.desc())
        .limit(limit)
    )
    return [
        ResourceDispatchItem(
            dispatch_id=log.id,
            request_id=log.request_id,
            request_label=request_label(need, place),
            quantity_dispatched=log.dispatched_quantity,
            dispatched_at=log.dispatched_at,
            notes=log.notes,
        )
        for log, need, place in rows
    ]


@router.get(
    "/{resource_id}/events",
    response_model=list[AuditEventItem],
    summary="A resource's audit events",
    description="Created, edited, stock changes, archived and restored, newest first. Its "
    "dispatches are the request's events: see /resources/{id}/dispatches.",
)
async def get_resource_events(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[AuditLogItem]:
    await resource_or_404(db, resource_id)
    return await entity_events(db, "resource", resource_id, limit)


@router.post(
    "",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a resource",
    dependencies=[Depends(admin_limit)],
)
async def create_resource(
    body: ResourceCreate,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> ResourceResponse:
    provider = await provider_or_422(db, body.provider_id)
    resource = Resource(id=uuid.uuid4(), provider=provider, **body.model_dump())
    db.add(resource)
    fields = (*DESCRIPTIVE, "resource_type", "quantity_available")
    after = snapshot(resource, fields) | {"resource_type": body.resource_type.value}
    db.add(audit_event("resource_created", resource.id, {}, after, "resource", actor=caller.id))
    return await saved(db, resource)


@router.patch(
    "/{resource_id}",
    response_model=ResourceResponse,
    summary="Edit a resource's provider, location name or coordinates",
    dependencies=[Depends(admin_limit)],
)
async def update_resource(
    resource_id: uuid.UUID,
    body: ResourceUpdate,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> ResourceResponse:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    resource = await lock_resource(db, resource_id)
    if "provider_id" in changes:
        resource.provider = await provider_or_422(db, changes.pop("provider_id"))
    before = snapshot(resource, DESCRIPTIVE)
    for field, value in changes.items():
        setattr(resource, field, value)
    resource.provider_id = resource.provider.id
    after = snapshot(resource, DESCRIPTIVE)
    changed = [f for f in DESCRIPTIVE if before[f] != after[f]]
    if changed:
        db.add(
            audit_event(
                "resource_updated",
                resource_id,
                {f: before[f] for f in changed},
                {f: after[f] for f in changed},
                "resource",
                actor=caller.id,
            )
        )
    return await saved(db, resource)


@router.post(
    "/{resource_id}/stock",
    response_model=ResourceResponse,
    summary="Add or remove units, with a reason",
    dependencies=[Depends(stock_limit)],
)
async def change_stock(
    resource_id: uuid.UUID,
    body: StockChange,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> ResourceResponse:
    # The lock makes this read-modify-write safe: a dispatch committing at the same moment is
    # either already in quantity_available or waits for this commit, never lost.
    resource = await lock_resource(db, resource_id)
    before = resource.quantity_available
    if before + body.change < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Resource {resource_id} has {before} units; removing {-body.change} "
                "would leave fewer than 0"
            ),
        )
    resource.quantity_available = before + body.change
    db.add(
        audit_event(
            "stock_changed",
            resource_id,
            {"quantity_available": before},
            {
                "quantity_available": resource.quantity_available,
                "change": body.change,
                "reason": body.reason,
            },
            "resource",
            actor=caller.id,
        )
    )
    return await saved(db, resource)


async def set_archived(
    db: AsyncSession, resource_id: uuid.UUID, *, archive: bool, actor: uuid.UUID
) -> ResourceResponse:
    resource = await lock_resource(db, resource_id)
    if (resource.archived_at is not None) == archive:
        state = "already archived" if archive else "not archived"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"Resource {resource_id} is {state}"
        )
    before = {"archived_at": resource.archived_at and resource.archived_at.isoformat()}
    resource.archived_at = datetime.now(UTC) if archive else None
    after = {"archived_at": resource.archived_at and resource.archived_at.isoformat()}
    action = "resource_archived" if archive else "resource_restored"
    db.add(audit_event(action, resource_id, before, after, "resource", actor=actor))
    return await saved(db, resource)


@router.post(
    "/{resource_id}/archive",
    response_model=ResourceResponse,
    summary="Archive a resource: never matched or dispatched until restored",
    dependencies=[Depends(admin_limit)],
)
async def archive_resource(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> ResourceResponse:
    return await set_archived(db, resource_id, archive=True, actor=caller.id)


@router.post(
    "/{resource_id}/restore",
    response_model=ResourceResponse,
    summary="Restore an archived resource",
    dependencies=[Depends(admin_limit)],
)
async def restore_resource(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> ResourceResponse:
    return await set_archived(db, resource_id, archive=False, actor=caller.id)
