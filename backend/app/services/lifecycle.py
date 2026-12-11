"""
Request lifecycle (gameplan 6.1): the one place a request's status changes.

`check_transition` holds the rules and takes plain values; `change_status` applies a checked change
to a request and returns its audit event. Every route goes through `change_status`; none sets
`status` itself. Each change's audit row also brings the reporter's message for it, through
the outbox's flush listener (services/outbox.py).
"""

import enum
import uuid

from app.models.audit import AuditEvent
from app.models.crisis import CrisisRequest, RequestStatus
from app.models.user import Role

# Registers the flush listener that writes a reporter's message for every status_changed row
# (gameplan 8.5): wherever a status changes, its message comes with it.
from app.services import outbox as _outbox  # noqa: F401

S = RequestStatus


class Mode(enum.Enum):
    AUTOMATIC = "automatic"  # only as a side effect of a dispatch
    MANUAL = "manual"  # only through POST /requests/{id}/status
    BOTH = "both"


# Every allowed (from, to) pair and who may make it. Anything else is refused.
TRANSITIONS: dict[tuple[RequestStatus, RequestStatus], Mode] = {
    (S.NEW, S.IN_PROGRESS): Mode.AUTOMATIC,  # the first dispatch
    # Automatic once fulfilled >= requested; by hand only when the requested quantity is unknown.
    (S.IN_PROGRESS, S.FULFILLED): Mode.BOTH,
    (S.FULFILLED, S.CLOSED): Mode.MANUAL,
    (S.NEW, S.CANCELLED): Mode.MANUAL,
    (S.IN_PROGRESS, S.CANCELLED): Mode.MANUAL,
    (S.NEW, S.DUPLICATE): Mode.MANUAL,
    (S.IN_PROGRESS, S.DUPLICATE): Mode.MANUAL,
}

# Who may act on a request: the roles of the dispatcher policy (app/api/policies.py).
REQUEST_ACTION_ROLES = frozenset({Role.DISPATCHER, Role.ADMIN})

# Dispatch and matching are allowed only while the request is still open.
DISPATCHABLE = frozenset({S.NEW, S.IN_PROGRESS})


class Action(enum.StrEnum):
    """What a dispatcher can do to a request by hand; GET /requests/{id} lists the allowed ones."""

    CORRECT_QUANTITY = "correct_quantity"
    MARK_FULFILLED = "mark_fulfilled"
    CLOSE = "close"
    CANCEL = "cancel"
    DUPLICATE = "duplicate"


# The status each status-changing action asks for (POST /requests/{id}/status).
ACTION_TARGETS: dict[Action, RequestStatus] = {
    Action.MARK_FULFILLED: S.FULFILLED,
    Action.CLOSE: S.CLOSED,
    Action.CANCEL: S.CANCELLED,
    Action.DUPLICATE: S.DUPLICATE,
}


class Cause(enum.StrEnum):
    """What made an automatic status change happen; recorded in its audit event."""

    DISPATCH = "dispatch"
    QUANTITY_CORRECTION = "quantity_correction"


class TransitionRefused(Exception):
    """The change isn't allowed from the current state: a 409."""

    def __init__(self, current: RequestStatus, target: RequestStatus, why: str = "") -> None:
        message = f"Can't change a request from {current.value} to {target.value}"
        super().__init__(f"{message}: {why}" if why else message)


class TransitionInvalid(ValueError):
    """The change is allowed but its input isn't (missing reason, bad duplicate_of): a 422."""


def check_transition(
    current: RequestStatus,
    target: RequestStatus,
    *,
    manual: bool,
    request_id: uuid.UUID,
    requested_quantity: int | None,
    fulfilled_quantity: int,
    reason: str | None = None,
    duplicate_of: uuid.UUID | None = None,
) -> None:
    """Raise TransitionRefused or TransitionInvalid unless this change is allowed."""
    mode = TRANSITIONS.get((current, target))
    if mode is None:
        raise TransitionRefused(current, target)
    if mode is Mode.AUTOMATIC and manual:
        raise TransitionRefused(current, target, "it happens only on a dispatch")
    if mode is Mode.MANUAL and not manual:
        raise TransitionRefused(current, target, "only a dispatcher can make this change")

    if target is S.FULFILLED:
        if manual and requested_quantity is not None:
            raise TransitionRefused(
                current,
                target,
                f"{requested_quantity} units were requested, so it becomes fulfilled "
                "when the dispatches cover them",
            )
        if not manual and (requested_quantity is None or fulfilled_quantity < requested_quantity):
            raise TransitionRefused(current, target, "the need isn't met yet")

    if target is S.CANCELLED and not reason:
        raise TransitionInvalid("A reason is required to cancel a request")
    if target is S.DUPLICATE:
        if duplicate_of is None:
            raise TransitionInvalid("duplicate_of is required to mark a request as a duplicate")
        if duplicate_of == request_id:
            raise TransitionInvalid("A request can't be a duplicate of itself")
    elif duplicate_of is not None:
        raise TransitionInvalid("duplicate_of is only allowed with status duplicate")


def allowed_actions(
    current: RequestStatus,
    requested_quantity: int | None,
    fulfilled_quantity: int,
    role: Role | None,
) -> list[Action]:
    """The actions the routes would accept now from this caller, by their own checks: the role
    must pass the dispatcher policy (none when signed out), a quantity correction needs an open
    request (ensure_open), a status change needs check_transition to pass. A TransitionInvalid only
    means the input is still missing (a reason, the original), so the action is allowed; a
    TransitionRefused means it isn't."""
    if role not in REQUEST_ACTION_ROLES:
        return []
    actions = [Action.CORRECT_QUANTITY] if current in DISPATCHABLE else []
    for action, target in ACTION_TARGETS.items():
        try:
            check_transition(
                current,
                target,
                manual=True,
                request_id=uuid.UUID(int=0),  # no input is given, so no id is compared to it
                requested_quantity=requested_quantity,
                fulfilled_quantity=fulfilled_quantity,
            )
        except TransitionRefused:
            continue
        except TransitionInvalid:
            pass
        actions.append(action)
    return actions


def audit_event(
    action: str,
    entity_id: uuid.UUID,
    before: dict,
    after: dict,
    entity_type: str = "request",
    *,
    actor: uuid.UUID | None,
) -> AuditEvent:
    """An audit row; actor is the signed-in user's id (null for a public caller). Callers add it in
    the change's transaction."""
    return AuditEvent(
        actor=str(actor) if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        changes={"before": before, "after": after},
    )


def change_status(
    request: CrisisRequest,
    target: RequestStatus,
    *,
    manual: bool,
    reason: str | None = None,
    duplicate_of: uuid.UUID | None = None,
    cause: Cause | None = None,
    cause_event_id: int | None = None,
    actor: uuid.UUID | None,
) -> AuditEvent:
    """Check and apply a change to a request the caller holds locked; return its audit row. An
    automatic change records its cause and the id of the cause's own audit event; its actor is the
    user whose change caused it."""
    check_transition(
        request.status,
        target,
        manual=manual,
        request_id=request.id,
        requested_quantity=request.requested_quantity,
        fulfilled_quantity=request.fulfilled_quantity,
        reason=reason,
        duplicate_of=duplicate_of,
    )
    before = {"status": request.status.value}
    request.status = target
    after: dict = {"status": target.value, "automatic": not manual}
    if cause is not None:
        after["cause"] = cause.value
        after["cause_event_id"] = cause_event_id
    if manual:
        request.status_reason = reason
        request.duplicate_of = duplicate_of
        if reason:
            after["reason"] = reason
        if duplicate_of:
            after["duplicate_of"] = str(duplicate_of)
    return audit_event("status_changed", request.id, before, after, actor=actor)


def fulfil_if_met(
    request: CrisisRequest, cause: Cause, cause_event_id: int, actor: uuid.UUID | None
) -> list[AuditEvent]:
    """IN_PROGRESS -> FULFILLED once the dispatches cover the requested quantity: after a dispatch,
    or after a dispatcher corrects the quantity (the cause, whose audit event has cause_event_id).
    An audit event if it moved, else nothing."""
    if (
        request.status is S.IN_PROGRESS
        and request.requested_quantity is not None
        and request.fulfilled_quantity >= request.requested_quantity
    ):
        return [
            change_status(
                request,
                S.FULFILLED,
                manual=False,
                cause=cause,
                cause_event_id=cause_event_id,
                actor=actor,
            )
        ]
    return []


def advance_after_dispatch(
    request: CrisisRequest, dispatch_event_id: int, actor: uuid.UUID | None
) -> list[AuditEvent]:
    """The automatic moves after a dispatch updated fulfilled_quantity: NEW -> IN_PROGRESS, then
    IN_PROGRESS -> FULFILLED once the need is met. Returns one audit event per move, each naming
    the dispatch's audit event as its cause."""
    cause = Cause.DISPATCH
    events = []
    if request.status is S.NEW:
        events.append(
            change_status(
                request,
                S.IN_PROGRESS,
                manual=False,
                cause=cause,
                cause_event_id=dispatch_event_id,
                actor=actor,
            )
        )
    return events + fulfil_if_met(request, cause, dispatch_event_id, actor)
