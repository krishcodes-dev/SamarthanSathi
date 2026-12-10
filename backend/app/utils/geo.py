import math


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth (in km).

    Uses the Haversine formula.
    Accurate for city-scale and regional distances.

    Args:
        lat1, lon1: Latitude & longitude of point 1
        lat2, lon2: Latitude & longitude of point 2

    Returns:
        Distance in kilometers (float)
    """
    R = 6371.0  # Earth radius in kilometers

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return round(R * c, 3)  # round for UI stability


# The service region, (min_lat, max_lat, min_lng, max_lng): Greater Mumbai with Thane and Navi
# Mumbai, a few km beyond the landmark table and the seeded resources, so a resource can't be put
# in another city by a typo (ADR 0026).
MUMBAI_SERVICE_REGION = (18.85, 19.35, 72.75, 73.10)


def in_service_region(lat: float, lng: float) -> bool:
    min_lat, max_lat, min_lng, max_lng = MUMBAI_SERVICE_REGION
    return min_lat <= lat <= max_lat and min_lng <= lng <= max_lng
