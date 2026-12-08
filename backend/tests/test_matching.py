"""
Matching: weight profiles, distance and quantity scores, the five scenarios from the old
`test_matching.py` print script, and the edge cases in the investigation report (section 6.4).
Pure functions on in-memory Resource objects; no database.
"""

import uuid

import pytest

from app.models.crisis import AvailabilityStatus, ResourceType
from app.services import matching
from app.services.matching import (
    MAX_MATCH_RADIUS_KM,
    URGENCY_PROFILES,
    calculate_match_score,
    match_crisis_request,
    score_distance,
    score_quantity,
)
from app.utils.geo import haversine_distance
from tests.factories import build_resource


def res(name: str, kind: ResourceType, qty: int, lat: float, lng: float, **kw) -> object:
    return build_resource(
        id=uuid.uuid4(),
        provider_name=name,
        resource_type=kind,
        quantity_available=qty,
        latitude=lat,
        longitude=lng,
        location_name=name,
        **kw,
    )


# The mock resources from the old script.
COOPER = res("Cooper Hospital", ResourceType.MEDICAL, 10, 19.0562, 72.8341)
LILAVATI = res("Lilavati Hospital", ResourceType.MEDICAL, 5, 19.0539, 72.8307)
KEM = res(
    "KEM Hospital",
    ResourceType.MEDICAL,
    20,
    18.9934,
    72.8413,
    availability_status=AvailabilityStatus.PARTIALLY_AVAILABLE,
)
ANDHERI_RELIEF = res("Andheri Relief Center", ResourceType.BLANKETS, 100, 19.1197, 72.8464)
MALAD_SHELTER = res("Malad Shelter", ResourceType.BLANKETS, 30, 19.1868, 72.8482)
BANDRA_KITCHEN = res("Bandra Kitchen", ResourceType.FOOD, 200, 19.0544, 72.8419)
MOCK_RESOURCES = [COOPER, LILAVATI, KEM, ANDHERI_RELIEF, MALAD_SHELTER, BANDRA_KITCHEN]


def request(lat: float, lng: float, need: str, qty: int | None, level: str) -> dict:
    return {
        "latitude": lat,
        "longitude": lng,
        "need_type": need,
        "quantity": qty,
        "urgency_level": level,
    }


def names(matches: list[dict]) -> list[str]:
    return [m["provider_name"] for m in matches]


# ----- weight profiles and component scores -----


@pytest.mark.parametrize("code", ["U1", "U2", "U3", "U4", "U5"])
def test_profile_weights_sum_to_one(code: str) -> None:
    assert sum(URGENCY_PROFILES[code].values()) == pytest.approx(1.0)


def test_distance_weight_falls_as_urgency_falls() -> None:
    weights = [URGENCY_PROFILES[c]["distance"] for c in ["U1", "U2", "U3", "U4", "U5"]]
    assert weights == sorted(weights, reverse=True)


@pytest.mark.parametrize(("km", "score"), [(0, 100), (5, 75), (10, 50), (20, 0), (1000, 0)])
def test_distance_score_decays_linearly_to_zero_at_20km(km: float, score: float) -> None:
    assert score_distance(km)[0] == pytest.approx(score)


def test_partial_quantity_scores_the_ratio() -> None:
    score, _, is_partial = score_quantity(requested_qty=15, available_qty=5)
    assert score == pytest.approx(100 * 5 / 15)
    assert is_partial


def test_full_quantity_scores_100() -> None:
    assert score_quantity(requested_qty=5, available_qty=5)[0::2] == (100.0, False)


@pytest.mark.parametrize("requested", [None, 0, -3])
def test_missing_or_non_positive_request_counts_as_full(requested: int | None) -> None:
    assert score_quantity(requested_qty=requested, available_qty=4)[0::2] == (100.0, False)


def test_nothing_available_scores_zero() -> None:
    assert score_quantity(requested_qty=5, available_qty=0)[0] == 0.0


@pytest.mark.parametrize("level", ["", "U9", "garbage"])
def test_unknown_level_falls_back_to_u4_profile(level: str) -> None:
    _, reasoning, _ = calculate_match_score(5.0, 1, level, COOPER)
    assert "Weight: 30%" in reasoning[1] and "Weight: 70%" in reasoning[2]  # U4: 0.3 / 0.7


def test_same_spot_gets_full_distance_score() -> None:
    _, reasoning, _ = calculate_match_score(0.0, 1, "U1 - Critical", COOPER)
    assert "0.0km (Score: 100" in reasoning[1]


# ----- the old script's five scenarios -----


def test_critical_nearby_ranks_closest_first() -> None:
    req = request(19.0550, 72.8350, "medical", 3, "U1 - Critical")
    matches = match_crisis_request(req, MOCK_RESOURCES, top_n=3)
    assert names(matches) == ["Cooper Hospital", "Lilavati Hospital", "KEM Hospital"]
    assert matches[0]["distance_km"] < 0.5


def test_high_urgency_flags_partial_fulfilment() -> None:
    req = request(19.0000, 72.8200, "medical", 15, "U2 - High")
    matches = {m["provider_name"]: m for m in match_crisis_request(req, MOCK_RESOURCES, top_n=3)}
    assert names(list(matches.values()))[0] == "KEM Hospital"  # the only one with 15+ in stock
    assert not matches["KEM Hospital"]["is_partial_fulfillment"]
    assert matches["Cooper Hospital"]["is_partial_fulfillment"]
    assert matches["Cooper Hospital"]["fulfillment_ratio"] == 0.67
    assert matches["Lilavati Hospital"]["fulfillment_ratio"] == 0.33


def test_low_urgency_large_quantity_prefers_full_stock() -> None:
    req = request(19.1200, 72.8500, "blankets", 50, "U4 - Low")
    matches = match_crisis_request(req, MOCK_RESOURCES, top_n=3)
    assert names(matches) == ["Andheri Relief Center", "Malad Shelter"]
    assert matches[1]["is_partial_fulfillment"] and matches[1]["fulfillment_ratio"] == 0.6


def test_unspecified_quantity_is_full_fulfilment() -> None:
    req = request(19.0600, 72.8400, "food", None, "U3 - Medium")
    matches = match_crisis_request(req, MOCK_RESOURCES, top_n=3)
    assert names(matches) == ["Bandra Kitchen"]
    assert matches[0]["fulfillment_ratio"] == 1.0 and not matches[0]["is_partial_fulfillment"]


def test_critical_far_away_scores_at_the_floor() -> None:
    # Over 20 km, the distance score is 0, so U1 keeps only its 20% quantity weight.
    req = request(19.2500, 72.8600, "medical", 5, "U1 - Critical")
    matches = match_crisis_request(req, MOCK_RESOURCES, top_n=3)
    assert len(matches) == 3
    assert all(m["match_score"] == 0.2 and m["distance_km"] > 20 for m in matches)


# ----- general behaviour and edge cases -----


def test_matches_are_sorted_by_score_descending() -> None:
    req = request(19.0, 72.82, "medical", 15, "U2 - High")
    scores = [m["match_score"] for m in match_crisis_request(req, MOCK_RESOURCES, top_n=10)]
    assert scores == sorted(scores, reverse=True)


def test_top_n_limits_results() -> None:
    req = request(19.0550, 72.8350, "medical", 3, "U1 - Critical")
    assert len(match_crisis_request(req, MOCK_RESOURCES, top_n=1)) == 1


def test_no_resources_returns_empty() -> None:
    req = request(19.0550, 72.8350, "medical", 3, "U1 - Critical")
    assert match_crisis_request(req, [], top_n=3) == []


def test_no_resource_of_that_type_returns_empty() -> None:
    req = request(19.0550, 72.8350, "transport", 3, "U1 - Critical")
    assert match_crisis_request(req, MOCK_RESOURCES, top_n=3) == []


def test_missing_required_field_raises() -> None:
    with pytest.raises(ValueError):
        match_crisis_request({"latitude": 19.0, "need_type": "food"}, MOCK_RESOURCES)


def test_empty_stock_is_not_matched() -> None:
    empty = res("Empty Clinic", ResourceType.MEDICAL, 0, 19.0562, 72.8341)
    req = request(19.0562, 72.8341, "medical", 2, "U1 - Critical")
    assert match_crisis_request(req, [empty], top_n=3) == []


def test_unavailable_resource_is_not_matched() -> None:
    closed = res(
        "Closed Clinic",
        ResourceType.MEDICAL,
        10,
        19.0562,
        72.8341,
        availability_status=AvailabilityStatus.UNAVAILABLE,
    )
    req = request(19.0562, 72.8341, "medical", 2, "U1 - Critical")
    assert match_crisis_request(req, [closed], top_n=3) == []


def test_resource_in_another_city_is_not_matched() -> None:
    delhi = res("Delhi Depot", ResourceType.FOOD, 500, 28.7041, 77.1025)
    req = request(19.0760, 72.8777, "food", 10, "U5 - Minimal")  # Mumbai, about 1,150 km away
    assert match_crisis_request(req, [delhi], top_n=3) == []


def test_tie_order_does_not_depend_on_input_order() -> None:
    a = res("Twin A", ResourceType.WATER, 10, 19.0562, 72.8341)
    b = res("Twin B", ResourceType.WATER, 10, 19.0562, 72.8341)
    req = request(19.0562, 72.8341, "water", 5, "U3 - Medium")
    forward = names(match_crisis_request(req, [a, b], top_n=2))
    backward = names(match_crisis_request(req, [b, a], top_n=2))
    assert forward == backward


# ----- Phase 3.4: radius cap, tie-break, one distance computation -----

# One degree of latitude is about 111.2 km; resources are placed due north of the request.
KM_PER_DEGREE_LAT = 111.195
ORIGIN = (19.0, 72.85)


def due_north(km: float, name: str = "R", kind: ResourceType = ResourceType.FOOD) -> object:
    return res(name, kind, 50, ORIGIN[0] + km / KM_PER_DEGREE_LAT, ORIGIN[1])


LEVELS = ["U1 - Critical", "U2 - High", "U3 - Medium", "U4 - Low", "U5 - Minimal"]
PUNE = (18.5204, 73.8567)  # about 120 km from Mumbai
DELHI = (28.7041, 77.1025)  # about 1,150 km from Mumbai
SOUTH_MUMBAI = (18.9067, 72.8147)  # Colaba


def test_radius_cap_is_60_km():
    assert MAX_MATCH_RADIUS_KM == 60.0


@pytest.mark.parametrize("level", LEVELS)
def test_resource_just_inside_the_cap_is_matched_and_just_outside_is_not(level: str) -> None:
    inside = due_north(MAX_MATCH_RADIUS_KM - 0.5, "Inside")
    outside = due_north(MAX_MATCH_RADIUS_KM + 0.5, "Outside")
    req = request(*ORIGIN, "food", 10, level)
    assert names(match_crisis_request(req, [inside, outside], top_n=5)) == ["Inside"]


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("city", [PUNE, DELHI], ids=["pune", "delhi"])
def test_other_cities_are_not_matched(level: str, city: tuple[float, float]) -> None:
    depot = res("Depot", ResourceType.FOOD, 500, *city)
    req = request(19.0760, 72.8777, "food", 10, level)
    assert match_crisis_request(req, [depot], top_n=3) == []


def test_critical_request_in_south_mumbai_matches_a_resource_35_km_north():
    north = res(
        "North", ResourceType.MEDICAL, 5, SOUTH_MUMBAI[0] + 35 / KM_PER_DEGREE_LAT, SOUTH_MUMBAI[1]
    )
    req = request(*SOUTH_MUMBAI, "medical", 2, "U1 - Critical")
    matches = match_crisis_request(req, [north], top_n=1)
    assert names(matches) == ["North"] and 34 < matches[0]["distance_km"] < 36


@pytest.mark.parametrize("level", ["", "U9", "garbage"])
def test_unknown_level_uses_the_same_cap(level: str) -> None:
    req = request(*ORIGIN, "food", 10, level)
    inside = due_north(MAX_MATCH_RADIUS_KM - 0.5, "Inside")
    outside = due_north(MAX_MATCH_RADIUS_KM + 0.5, "Outside")
    assert names(match_crisis_request(req, [inside, outside], top_n=5)) == ["Inside"]


def test_equal_scores_break_ties_by_distance() -> None:
    # Both are past 20 km, so the distance score is 0 and both score on quantity alone.
    nearer, farther = due_north(22, "Nearer"), due_north(25, "Farther")
    req = request(*ORIGIN, "food", 10, "U3 - Medium")
    matches = match_crisis_request(req, [farther, nearer], top_n=2)
    assert matches[0]["match_score"] == matches[1]["match_score"]
    assert names(matches) == ["Nearer", "Farther"]


def test_equal_score_and_distance_break_ties_by_id() -> None:
    spot = {"resource_type": ResourceType.WATER, "latitude": 19.0562, "longitude": 72.8341}
    a = build_resource(id=uuid.UUID(int=2), provider_name="A", **spot)
    b = build_resource(id=uuid.UUID(int=1), provider_name="B", **spot)
    req = request(19.0562, 72.8341, "water", 5, "U3 - Medium")
    assert names(match_crisis_request(req, [a, b], top_n=2)) == ["B", "A"]


def test_distance_is_computed_once_per_resource(monkeypatch) -> None:
    calls = []

    def counting(*args):
        calls.append(args)
        return haversine_distance(*args)

    monkeypatch.setattr(matching, "haversine_distance", counting)
    req = request(19.0550, 72.8350, "medical", 3, "U1 - Critical")
    match_crisis_request(req, MOCK_RESOURCES, top_n=3)
    medical = [r for r in MOCK_RESOURCES if r.resource_type == ResourceType.MEDICAL]
    assert len(calls) == len(medical)


def test_partially_available_resource_is_still_matched() -> None:
    req = request(18.9934, 72.8413, "medical", 5, "U1 - Critical")
    assert "KEM Hospital" in names(match_crisis_request(req, [KEM], top_n=1))
