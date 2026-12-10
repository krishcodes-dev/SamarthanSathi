"""Lifecycle rules (gameplan 6.1) as plain values: every pair of states, by hand and automatic."""

import itertools
import uuid

import pytest

from app.models.crisis import CrisisRequest, RequestStatus
from app.services.lifecycle import (
    TransitionInvalid,
    TransitionRefused,
    advance_after_dispatch,
    change_status,
    check_transition,
)

S = RequestStatus
THIS, OTHER = uuid.uuid4(), uuid.uuid4()
ACTOR = uuid.uuid4()  # the signed-in user making the change

# Written out by hand from the gameplan, not copied from TRANSITIONS, so the test can disagree.
AUTOMATIC_ONLY = {(S.NEW, S.IN_PROGRESS)}
MANUAL_ONLY = {
    (S.FULFILLED, S.CLOSED),
    (S.NEW, S.CANCELLED),
    (S.IN_PROGRESS, S.CANCELLED),
    (S.NEW, S.DUPLICATE),
    (S.IN_PROGRESS, S.DUPLICATE),
}
BOTH = {(S.IN_PROGRESS, S.FULFILLED)}
FINAL = {S.CLOSED, S.CANCELLED, S.DUPLICATE}


def valid_inputs(target: RequestStatus, manual: bool) -> dict:
    """Inputs that satisfy the target's own conditions, so only the pair itself decides."""
    inputs: dict = {"request_id": THIS, "requested_quantity": 3, "fulfilled_quantity": 0}
    if target is S.FULFILLED:
        # By hand only when the quantity is unknown; automatically once it is met.
        if manual:
            inputs["requested_quantity"] = None
        else:
            inputs["fulfilled_quantity"] = 3
    if target is S.CANCELLED:
        inputs["reason"] = "flooded road, family moved"
    if target is S.DUPLICATE:
        inputs["duplicate_of"] = OTHER
    return inputs


def allowed(pair: tuple[RequestStatus, RequestStatus], manual: bool) -> bool:
    return pair in BOTH or pair in (MANUAL_ONLY if manual else AUTOMATIC_ONLY)


@pytest.mark.parametrize("manual", [True, False], ids=["manual", "automatic"])
@pytest.mark.parametrize(
    ("current", "target"),
    list(itertools.product(S, S)),
    ids=lambda s: s.value,
)
def test_every_pair_of_states(current, target, manual):
    if allowed((current, target), manual):
        check_transition(current, target, manual=manual, **valid_inputs(target, manual))
    else:
        with pytest.raises(TransitionRefused) as refused:
            check_transition(current, target, manual=manual, **valid_inputs(target, manual))
        # The 409 detail names where the request is and where it was asked to go.
        assert f"from {current.value} to {target.value}" in str(refused.value)


@pytest.mark.parametrize("final", sorted(FINAL))
def test_final_states_have_no_way_out(final):
    for target, manual in itertools.product(S, [True, False]):
        with pytest.raises(TransitionRefused):
            check_transition(final, target, manual=manual, **valid_inputs(target, manual))


def test_fulfilled_by_hand_is_refused_when_the_quantity_is_known():
    with pytest.raises(TransitionRefused, match="3 units were requested"):
        check_transition(
            S.IN_PROGRESS,
            S.FULFILLED,
            manual=True,
            request_id=THIS,
            requested_quantity=3,
            fulfilled_quantity=1,
        )


@pytest.mark.parametrize(("requested", "fulfilled"), [(3, 2), (None, 5)])
def test_fulfilled_automatically_needs_the_need_met(requested, fulfilled):
    with pytest.raises(TransitionRefused, match="isn't met"):
        check_transition(
            S.IN_PROGRESS,
            S.FULFILLED,
            manual=False,
            request_id=THIS,
            requested_quantity=requested,
            fulfilled_quantity=fulfilled,
        )


@pytest.mark.parametrize(
    ("target", "extra", "message"),
    [
        (S.CANCELLED, {}, "reason is required"),
        (S.CANCELLED, {"reason": ""}, "reason is required"),
        (S.DUPLICATE, {}, "duplicate_of is required"),
        (S.DUPLICATE, {"duplicate_of": THIS}, "duplicate of itself"),
        (S.CANCELLED, {"reason": "r", "duplicate_of": OTHER}, "only allowed with status duplicate"),
    ],
)
def test_invalid_input_for_an_allowed_change(target, extra, message):
    with pytest.raises(TransitionInvalid, match=message):
        check_transition(
            S.NEW,
            target,
            manual=True,
            request_id=THIS,
            requested_quantity=None,
            fulfilled_quantity=0,
            **extra,
        )


def request(status: RequestStatus, requested: int | None, fulfilled: int) -> CrisisRequest:
    return CrisisRequest(
        id=THIS, status=status, requested_quantity=requested, fulfilled_quantity=fulfilled
    )


@pytest.mark.parametrize(
    ("status", "requested", "fulfilled", "moves"),
    [
        (S.NEW, 3, 1, [S.IN_PROGRESS]),  # first dispatch, need not met
        (S.NEW, 3, 3, [S.IN_PROGRESS, S.FULFILLED]),  # first dispatch meets it
        (S.NEW, 3, 5, [S.IN_PROGRESS, S.FULFILLED]),  # more than asked: still met
        (S.IN_PROGRESS, 3, 2, []),
        (S.IN_PROGRESS, 3, 3, [S.FULFILLED]),
        (S.NEW, None, 9, [S.IN_PROGRESS]),  # unknown need: never fulfilled automatically
        (S.IN_PROGRESS, None, 9, []),
    ],
)
def test_moves_after_a_dispatch(status, requested, fulfilled, moves):
    crisis_request = request(status, requested, fulfilled)
    events = advance_after_dispatch(crisis_request, dispatch_event_id=41, actor=ACTOR)
    assert [e.changes["after"]["status"] for e in events] == [m.value for m in moves]
    for e in events:
        after = e.changes["after"]
        assert (after["automatic"], after["cause"], after["cause_event_id"]) == (
            True,
            "dispatch",
            41,
        )
        assert e.actor == str(ACTOR)  # the user whose dispatch caused it
    assert crisis_request.status is (moves[-1] if moves else status)


def test_a_manual_change_records_its_reason_and_audit_values():
    crisis_request = request(S.IN_PROGRESS, 3, 1)
    event = change_status(
        crisis_request, S.CANCELLED, manual=True, reason="family evacuated", actor=ACTOR
    )
    assert crisis_request.status is S.CANCELLED
    assert crisis_request.status_reason == "family evacuated"
    assert (event.action, event.entity_type, event.entity_id, event.actor) == (
        "status_changed",
        "request",
        THIS,
        str(ACTOR),
    )
    assert event.changes == {
        "before": {"status": "in_progress"},
        "after": {"status": "cancelled", "automatic": False, "reason": "family evacuated"},
    }


def test_a_refused_change_leaves_the_request_alone():
    crisis_request = request(S.CLOSED, 3, 3)
    with pytest.raises(TransitionRefused):
        change_status(crisis_request, S.CANCELLED, manual=True, reason="x", actor=None)
    assert crisis_request.status is S.CLOSED and crisis_request.status_reason is None


@pytest.mark.parametrize(
    ("requested", "fulfilled", "remaining"), [(5, 2, 3), (5, 5, 0), (5, 8, 0), (None, 4, None)]
)
def test_remaining_quantity(requested, fulfilled, remaining):
    assert request(S.IN_PROGRESS, requested, fulfilled).remaining_quantity == remaining
