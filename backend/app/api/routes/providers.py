"""Providers (gameplan 6.4): list, create, rename. No delete: resources point at them."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import require_admin, require_dispatcher
from app.api.routes.resources import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT
from app.core.database import get_db
from app.core.rate_limit import admin_limit
from app.models.crisis import Provider
from app.schemas.crisis import ProviderResponse, ProviderWrite
from app.services.auth import Principal
from app.services.lifecycle import audit_event

router = APIRouter(prefix="/providers", tags=["Providers"])


def name_taken(name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"A provider named {name!r} already exists (names are compared ignoring case)",
    )


async def save_or_409(db: AsyncSession, name: str) -> None:
    """Commit; the unique index on lower(name) decides a clash, even between two at once."""
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise name_taken(name) from error


@router.get("", response_model=list[ProviderResponse], summary="List providers")
async def list_providers(
    db: AsyncSession = Depends(get_db),
    _: Principal = Depends(require_dispatcher),
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
) -> list[Provider]:
    query = select(Provider).order_by(func.lower(Provider.name), Provider.id).limit(limit)
    return list(await db.scalars(query))


@router.post(
    "",
    response_model=ProviderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a provider",
    dependencies=[Depends(admin_limit)],
)
async def create_provider(
    body: ProviderWrite,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> Provider:
    provider = Provider(id=uuid.uuid4(), name=body.name)
    db.add(provider)
    db.add(
        audit_event(
            "provider_created", provider.id, {}, {"name": body.name}, "provider", actor=caller.id
        )
    )
    await save_or_409(db, body.name)
    await db.refresh(provider)
    return provider


@router.patch(
    "/{provider_id}",
    response_model=ProviderResponse,
    summary="Rename a provider",
    dependencies=[Depends(admin_limit)],
)
async def rename_provider(
    provider_id: uuid.UUID,
    body: ProviderWrite,
    db: AsyncSession = Depends(get_db),
    caller: Principal = Depends(require_admin),
) -> Provider:
    # Locked, so the audit's "before" is the name this rename replaced. NO KEY UPDATE: resources
    # being created or moved to this provider (foreign-key checks) don't wait for it.
    provider = await db.scalar(
        select(Provider)
        .where(Provider.id == provider_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Provider {provider_id} not found"
        )
    before = provider.name
    provider.name = body.name
    db.add(
        audit_event(
            "provider_renamed",
            provider_id,
            {"name": before},
            {"name": body.name},
            "provider",
            actor=caller.id,
        )
    )
    await save_or_409(db, body.name)
    return provider
