"""
Hybrid geocoding service combining local cache with external API fallback.

Uses a tiered approach:
1. Fast local fuzzy matching against landmark cache
2. Fallback to Nominatim (OpenStreetMap) for novel locations
3. Bounded cache of Nominatim answers, at most one Nominatim request per second
"""

import logging
from functools import lru_cache

from geopy.exc import GeopyError
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

from app.core.config import get_settings
from app.services.location import resolve_location as fuzzy_resolve_location

logger = logging.getLogger(__name__)

# Nominatim's usage policy requires an agent that identifies the application.
NOMINATIM_USER_AGENT = "samarthansathi_crisis_dispatcher"
NOMINATIM_TIMEOUT_S = 3  # a slow geocoder must not hold up a crisis report for long
NOMINATIM_MIN_INTERVAL_S = 1.0  # Nominatim's usage policy: at most one request per second
GEOCODE_CACHE_SIZE = 512  # distinct place names kept; bounded so unique junk text can't grow memory
DEFAULT_REGION = "Mumbai, India"  # the only city we serve (gameplan section 7)
REGION_MATCH_CONFIDENCE = 0.85  # found with the region appended: likely the right place
ANYWHERE_MATCH_CONFIDENCE = 0.65  # found only without the region: may be another city


@lru_cache(maxsize=1)
def _rate_limited_geocode() -> RateLimiter:
    """One shared Nominatim client behind a thread-safe 1 request/second limiter. No retries, and
    errors are raised rather than swallowed, so a failure is never cached as "not found"."""
    geolocator = Nominatim(user_agent=NOMINATIM_USER_AGENT, timeout=NOMINATIM_TIMEOUT_S)
    return RateLimiter(
        geolocator.geocode,
        min_delay_seconds=NOMINATIM_MIN_INTERVAL_S,
        max_retries=0,
        swallow_exceptions=False,
    )


@lru_cache(maxsize=GEOCODE_CACHE_SIZE)
def _geocode(query: str) -> tuple[str, float, float] | None:
    """Address and coordinates for a query, or None if Nominatim knows no such place. Cached,
    including "not found"; exceptions propagate and are not cached."""
    location = _rate_limited_geocode()(query)
    if location is None:
        return None
    return location.address, location.latitude, location.longitude


def resolve_location_smart(location_text: str, default_region: str = DEFAULT_REGION) -> dict | None:
    """
    Geocode a place name with OSM Nominatim: first inside the default region, then anywhere.

    Blocking (network I/O): call it from a worker thread, never on the event loop. Returns None when
    external geocoding is turned off (`GEOCODING_EXTERNAL_ENABLED`), when nothing is found, or when
    Nominatim fails.
    """
    if not get_settings().GEOCODING_EXTERNAL_ENABLED:
        return None

    query = " ".join(location_text.lower().split())
    try:
        found = _geocode(f"{query}, {default_region.lower()}")
        if found:
            address, lat, lng = found
            return {
                "location_name": address,
                "lat": lat,
                "lng": lng,
                "confidence": REGION_MATCH_CONFIDENCE,
                "source": "geocoder",
                "raw_location": location_text,
            }

        found = _geocode(query)
        if found:
            address, lat, lng = found
            return {
                "location_name": address,
                "lat": lat,
                "lng": lng,
                "confidence": ANYWHERE_MATCH_CONFIDENCE,
                "source": "geocoder_fallback",
                "raw_location": location_text,
                "flags": ["verify_city"],
            }
        return None
    except GeopyError as e:
        # The error's type only: the place is the reporter's text, and geopy's message can quote
        # the request URL, which holds it too (docs/privacy.md).
        logger.warning("Geocoding failed (%s)", type(e).__name__)
        return None


def resolve_location_hybrid(location_text: str) -> dict:
    """
    Hybrid location resolution combining fast local cache with external API.

    Strategy:
    1. Try local fuzzy matching first (fast, accurate for known places)
    2. Fall back to geocoding API for unknown locations
    3. Return best available result with confidence scoring

    Args:
        location_text: Location string to resolve

    Returns:
        Dict with location_name, lat, lng, confidence, source, flags
    """
    if not location_text:
        return {
            "location_name": None,
            "lat": None,
            "lng": None,
            "confidence": 0.0,
            "source": "none",
            "flags": ["missing_location"],
        }

    # Step 1: Try local fuzzy matching (your current landmarks)
    local_result = fuzzy_resolve_location(location_text)

    # If high-confidence local match, return immediately (fast path)
    if local_result and local_result.confidence and local_result.confidence > 0.85:
        return {
            "location_name": local_result.value,
            "lat": local_result.lat,
            "lng": local_result.lng,
            "confidence": local_result.confidence,
            "source": "local_cache",
            "method": "fuzzy_match",
        }

    # Step 2: Try external geocoding API (slow but comprehensive)
    api_result = resolve_location_smart(location_text)

    if api_result:
        # Use API result if better than local or if local failed
        if not local_result or api_result["confidence"] > local_result.confidence:
            # Preserve local alternatives if they exist (valuable context)
            if local_result and hasattr(local_result, "alternatives") and local_result.alternatives:
                api_result["alternatives"] = local_result.alternatives[:3]
                # Flag that we have ambiguity despite API match
                if "flags" not in api_result:
                    api_result["flags"] = []
                api_result["flags"].append("ambiguous_location")

            return api_result

    # Step 3: Return local result if we have one (even if low confidence)
    if local_result:
        result = {
            "location_name": local_result.value,
            "lat": local_result.lat,
            "lng": local_result.lng,
            "confidence": local_result.confidence,
            "source": "local_cache",
            "method": "fuzzy_match_uncertain",
        }

        # Add alternatives if available
        if hasattr(local_result, "alternatives") and local_result.alternatives:
            result["alternatives"] = local_result.alternatives[:3]

        return result

    # Step 4: No resolution possible
    return {
        "location_name": location_text,
        "lat": None,
        "lng": None,
        "confidence": 0.2,
        "source": "none",
        "flags": ["ambiguous_location", "manual_verification_needed"],
        "raw_text": location_text,
    }
