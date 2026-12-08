"""
Resource matching engine for crisis requests.

Matches crisis requests to available resources with urgency-aware weighting
and partial fulfillment support.
"""

from app.models.crisis import AvailabilityStatus, Resource
from app.utils.geo import haversine_distance

# ===== CONFIGURATION =====

# Distance thresholds
MAX_EFFECTIVE_DISTANCE_KM = 20.0  # Distance at which score becomes 0

# Urgency Profiles (Weights must sum to 1.0)
URGENCY_PROFILES = {
    "U1": {"distance": 0.80, "quantity": 0.20},  # Critical: Proximity is paramount
    "U2": {"distance": 0.70, "quantity": 0.30},  # High: strong distance preference
    "U3": {"distance": 0.50, "quantity": 0.50},  # Medium: balanced
    "U4": {"distance": 0.30, "quantity": 0.70},  # Low: quantity matters more
    "U5": {"distance": 0.20, "quantity": 0.80},  # Minimal: go far for bulk
}


def score_distance(distance_km: float) -> tuple[float, str]:
    """
    Score resource based on distance (0-100).
    Linear decay: 100 at 0km -> 0 at 20km
    """
    if distance_km >= MAX_EFFECTIVE_DISTANCE_KM:
        return 0.0, f"{distance_km:.1f}km (Too far)"

    # Linear scaling: (1 - d/max) * 100
    score = (1 - (distance_km / MAX_EFFECTIVE_DISTANCE_KM)) * 100
    return max(0.0, score), f"{distance_km:.1f}km"


def score_quantity(requested_qty: int | None, available_qty: int) -> tuple[float, str, bool]:
    """
    Score resource based on quantity match (0-100).
    Returns (score, reasoning, is_partial)
    """
    if available_qty <= 0:
        return 0.0, "None available", False

    # If no quantity requested, assume 100% score (perfect match)
    if requested_qty is None or requested_qty <= 0:
        return 100.0, f"Available: {available_qty}", False

    if available_qty >= requested_qty:
        # Full fulfillment
        return 100.0, f"Available: {available_qty} (Full)", False

    # Partial fulfillment ratio
    ratio = available_qty / requested_qty
    score = ratio * 100
    return score, f"Available: {available_qty} ({int(ratio * 100)}% of req)", True


# Furthest a resource may be and still be offered, by urgency level (ADR 0015). Beyond 20 km the
# distance score is already 0; these caps only stop far-away stock (another city) from ranking on
# quantity alone. Unmeasured judgement calls for Mumbai, to revisit with dispatch data.
MAX_RADIUS_KM = {
    "U1": 30.0,  # Critical: any resource in the city (centre to either end), nothing beyond it
    "U2": 40.0,  # High: the whole city plus the nearest suburbs (Thane, Navi Mumbai edge)
    "U3": 50.0,  # Medium: the inner metropolitan region (Thane, Navi Mumbai)
    "U4": 75.0,  # Low: the outer region (Kalyan, Vasai-Virar, Panvel); time matters less
    "U5": 100.0,  # Minimal: anywhere in the region, never another city (Pune is ~120 km)
}

FALLBACK_LEVEL = "U4"  # an unknown or missing level is treated as Low, not as an emergency
MIN_MATCH_SCORE = 0.2  # below this a match is noise (far and short of stock); hide it

AVAILABILITY_LABELS = {
    AvailabilityStatus.AVAILABLE: "Available",
    AvailabilityStatus.PARTIALLY_AVAILABLE: "Limited",
    AvailabilityStatus.DISPATCHED: "Dispatched",
    AvailabilityStatus.UNAVAILABLE: "Unavailable",
}


def level_code(urgency_level: str | None) -> str:
    """ "U1 - Critical" -> "U1". Unknown or missing levels fall back to FALLBACK_LEVEL."""
    code = urgency_level.split(" ")[0] if urgency_level else ""
    return code if code in URGENCY_PROFILES else FALLBACK_LEVEL


def calculate_match_score(
    distance_km: float,
    request_qty: int | None,
    urgency_level: str,
    resource: Resource,
) -> tuple[float, list[str], bool]:
    """
    Weighted score for one resource, normalised to 0-1, with its reasoning lines.
    Returns (score, reasoning, is_partial).
    """
    u_code = level_code(urgency_level)
    w_dist = URGENCY_PROFILES[u_code]["distance"]
    w_qty = URGENCY_PROFILES[u_code]["quantity"]

    dist_score, dist_text = score_distance(distance_km)
    qty_score, qty_text, is_partial = score_quantity(request_qty, resource.quantity_available)
    final_score_100 = (dist_score * w_dist) + (qty_score * w_qty)

    reasoning = [
        f"🎯 Match Score: {int(final_score_100)}/100 ({u_code} Profile)",
        f"📍 Distance: {dist_text} (Score: {int(dist_score)}, Weight: {int(w_dist * 100)}%)",
        f"📦 Capacity: {qty_text} (Score: {int(qty_score)}, Weight: {int(w_qty * 100)}%)",
        f"ℹ️ Status: {AVAILABILITY_LABELS.get(resource.availability_status, 'Unknown')}",
    ]
    return round(final_score_100 / 100.0, 2), reasoning, is_partial


def is_matchable(resource: Resource, distance_km: float, urgency_level: str) -> bool:
    """In stock, not marked unavailable, and inside the radius cap for this urgency level."""
    return (
        resource.quantity_available > 0
        and resource.availability_status != AvailabilityStatus.UNAVAILABLE
        and distance_km <= MAX_RADIUS_KM[level_code(urgency_level)]
    )


def match_resources(
    request_lat: float,
    request_lng: float,
    need_type: str,
    request_qty: int | None,
    urgency_level: str,
    available_resources: list[Resource],
    top_n: int = 3,
) -> list[dict]:
    """
    Best resources for a request: same type, matchable, scored, top N.

    Order: score descending, then distance ascending, then resource id, so ties come out the same
    way whatever order the database returns rows in.
    """
    matches = []
    for resource in available_resources:
        if resource.resource_type.value != need_type:
            continue
        distance_km = haversine_distance(
            request_lat, request_lng, resource.latitude, resource.longitude
        )
        if not is_matchable(resource, distance_km, urgency_level):
            continue

        match_score, reasoning, is_partial = calculate_match_score(
            distance_km, request_qty, urgency_level, resource
        )
        if match_score < MIN_MATCH_SCORE:
            continue

        if request_qty and request_qty > 0:
            fulfillment_ratio = min(resource.quantity_available / request_qty, 1.0)
        else:
            fulfillment_ratio = 1.0

        matches.append(
            {
                "resource_id": resource.id,
                "resource_type": resource.resource_type.value,
                "provider_name": resource.provider_name,
                "quantity_available": resource.quantity_available,
                "distance_km": round(distance_km, 2),
                "match_score": match_score,
                "reasoning": reasoning,
                "is_partial_fulfillment": is_partial,
                "fulfillment_ratio": round(fulfillment_ratio, 2),
                "location_name": resource.location_name,
            }
        )

    matches.sort(key=lambda m: (-m["match_score"], m["distance_km"], str(m["resource_id"])))
    return matches[:top_n]


def match_crisis_request(
    crisis_request: dict,
    available_resources: list[Resource],
    top_n: int = 3,
) -> list[dict]:
    """
    Match a request given as a dict with latitude, longitude, need_type and urgency_level
    (required) and quantity (optional). Raises ValueError if a required key is missing.
    """
    required = ["latitude", "longitude", "need_type", "urgency_level"]
    if not all(k in crisis_request for k in required):
        raise ValueError("Missing required fields in crisis_request")

    return match_resources(
        request_lat=crisis_request["latitude"],
        request_lng=crisis_request["longitude"],
        need_type=crisis_request["need_type"],
        request_qty=crisis_request.get("quantity"),
        urgency_level=crisis_request["urgency_level"],
        available_resources=available_resources,
        top_n=top_n,
    )
