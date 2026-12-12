"""Audit events as the API returns them (gameplan 7.5): each with its actor's email and a readable
name for what it changed (the subject of a row in the admins' audit log), from joins in the same
query, never one lookup per event. Names come from columns only, never a request's message text or
contact details."""

import uuid
from typing import Literal

from sqlalchemy import ColumnElement, Select, String, cast, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, Provider, Resource
from app.models.user import User
from app.schemas.crisis import AuditLogItem
from app.services.masking import mask_phones

EntityType = Literal["request", "resource", "provider"]

# A request whose need or place the extraction didn't find still gets a name a person can read.
UNKNOWN_NEED = "Unknown need"
UNKNOWN_PLACE = "place not identified"
UNKNOWN_PROVIDER = "Unknown provider"  # never expected: nothing is deleted (ADR 0026)


def request_label(need_type: str | None, location: str | None) -> str:
    """'Water · Dadar station': the request's need and place. The place is the extraction's, so a
    phone number in it is masked (ADR 0031)."""
    need = need_type.replace("_", " ").capitalize() if need_type else UNKNOWN_NEED
    return f"{need} · {mask_phones(location) or UNKNOWN_PLACE}"


def resource_label(provider: str | None, location: str | None) -> str:
    """'Lilavati Hospital · Bandra West': the resource's provider and place."""
    return f"{provider or UNKNOWN_PROVIDER} · {location or UNKNOWN_PLACE}"


_request = aliased(CrisisRequest)
_resource = aliased(Resource)
_resource_provider = aliased(Provider)
_provider = aliased(Provider)
_dispatched_from = aliased(Resource)
_dispatched_from_provider = aliased(Provider)


def _labelled() -> Select:
    """Events with the actor's email and the columns of every label. Outer joins: an event
    matches only the row of its own entity type."""
    # A dispatch names its resource in changes.after.resource_id (routes/requests.py).
    dispatched_resource = cast(AuditEvent.changes["after"]["resource_id"].astext, UUID)
    return (
        select(
            AuditEvent,
            User.email,
            _request.need_type,
            _request.extraction["location"].astext,
            _resource_provider.name,
            _resource.location_name,
            _provider.name,
            _dispatched_from_provider.name,
            _dispatched_from.location_name,
        )
        # audit_events.actor holds the user id as text (migration 0006).
        .outerjoin(User, cast(User.id, String) == AuditEvent.actor)
        .outerjoin(
            _request,
            (AuditEvent.entity_type == "request") & (_request.id == AuditEvent.entity_id),
        )
        .outerjoin(
            _resource,
            (AuditEvent.entity_type == "resource") & (_resource.id == AuditEvent.entity_id),
        )
        .outerjoin(_resource_provider, _resource_provider.id == _resource.provider_id)
        .outerjoin(
            _provider,
            (AuditEvent.entity_type == "provider") & (_provider.id == AuditEvent.entity_id),
        )
        .outerjoin(
            _dispatched_from,
            (AuditEvent.action == "dispatched") & (_dispatched_from.id == dispatched_resource),
        )
        .outerjoin(
            _dispatched_from_provider,
            _dispatched_from_provider.id == _dispatched_from.provider_id,
        )
    )


async def audit_items(
    db: AsyncSession, *conditions: ColumnElement[bool], limit: int
) -> list[AuditLogItem]:
    """The events matching `conditions`, newest first: the id is the write order, also within
    one transaction (ADR 0025)."""
    query = _labelled().where(*conditions).order_by(AuditEvent.id.desc()).limit(limit)
    items = []
    for row in await db.execute(query):
        event, email, need, place, res_provider, res_place, provider, from_provider, from_place = (
            row
        )
        if event.entity_type == "request":
            label = request_label(need, place)
        elif event.entity_type == "resource":
            label = resource_label(res_provider, res_place)
        else:
            label = provider or UNKNOWN_PROVIDER
        dispatched = event.action == "dispatched"
        items.append(
            AuditLogItem(
                id=event.id,
                occurred_at=event.occurred_at,
                actor=event.actor,
                actor_email=email,
                action=event.action,
                changes=event.changes,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                entity_label=label,
                resource_label=resource_label(from_provider, from_place) if dispatched else None,
            )
        )
    return items


async def entity_events(
    db: AsyncSession, entity_type: EntityType, entity_id: uuid.UUID, limit: int
) -> list[AuditLogItem]:
    """One entity's own events, newest first; served by ix_audit_events_entity."""
    return await audit_items(
        db,
        AuditEvent.entity_type == entity_type,
        AuditEvent.entity_id == entity_id,
        limit=limit,
    )
