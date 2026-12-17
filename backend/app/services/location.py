"""
Location resolution service with fuzzy matching against landmark registry.

Resolves extracted location strings to geocoordinates without external API calls.
"""

import re

from fuzzywuzzy import fuzz

# In-memory landmark registry for Mumbai
# Format: "Landmark Name": (latitude, longitude, "category")
MUMBAI_LANDMARKS = {
    # Railway Stations
    "Andheri Station": (19.1197, 72.8464, "station"),
    "Andheri East": (19.1136, 72.8697, "area"),
    "Andheri West": (19.1358, 72.8269, "area"),
    "Bandra Station": (19.0544, 72.8419, "station"),
    "Bandra East": (19.0596, 72.8526, "area"),
    "Bandra West": (19.0596, 72.8295, "area"),
    "Churchgate Station": (18.9354, 72.8274, "station"),
    "Dadar Station": (19.0176, 72.8433, "station"),
    "Dadar East": (19.0189, 72.8478, "area"),
    "Dadar West": (19.0189, 72.8393, "area"),
    "Ghatkopar Station": (19.0866, 72.9081, "station"),
    "Ghatkopar East": (19.0866, 72.9155, "area"),
    "Ghatkopar West": (19.0866, 72.9007, "area"),
    "Ghatkoppar": (19.0866, 72.9081, "station"),  # Common misspelling
    "Kurla Station": (19.0661, 72.8790, "station"),
    "Kurla West": (19.0728, 72.8826, "area"),
    "Kurla East": (19.0658, 72.8898, "area"),
    "Malad Station": (19.1868, 72.8482, "station"),
    "Malad East": (19.1868, 72.8569, "area"),
    "Malad West": (19.1868, 72.8395, "area"),
    "Santacruz Station": (19.0813, 72.8409, "station"),
    "Santacruz East": (19.0813, 72.8496, "area"),
    "Santacruz West": (19.0813, 72.8322, "area"),
    "Mumbai Central": (18.9689, 72.8195, "station"),
    "Borivali Station": (19.2304, 72.8577, "station"),
    "Goregaon Station": (19.1650, 72.8511, "station"),
    "Jogeshwari Station": (19.1357, 72.8490, "station"),
    "Vile Parle Station": (19.1005, 72.8444, "station"),
    "Vikhroli Station": (19.1117, 72.9252, "station"),
    "Mulund Station": (19.1726, 72.9560, "station"),
    "Thane Station": (19.1871, 72.9781, "station"),
    "Powai": (19.1176, 72.9060, "area"),
    "Juhu": (19.1075, 72.8263, "area"),
    "Dharavi": (19.0445, 72.8547, "area"),
    # Hospitals
    "Cooper Hospital": (19.1078, 72.8362, "hospital"),  # Juhu / Vile Parle West, by OSM
    "Lilavati Hospital": (19.0539, 72.8307, "hospital"),
    "KEM Hospital": (18.9934, 72.8413, "hospital"),
    "Sion Hospital": (19.0348, 72.8582, "hospital"),
    "Nair Hospital": (18.9730, 72.8219, "hospital"),
    "Rajawadi Hospital": (19.0788, 72.9014, "hospital"),  # Ghatkopar East
    # Landmarks & Places
    "Powai Lake": (19.1284, 72.9057, "landmark"),
    "Juhu Beach": (19.0969, 72.8266, "landmark"),
    "Gateway of India": (18.9220, 72.8347, "landmark"),
    "Marine Drive": (18.9432, 72.8236, "landmark"),
    "Versova": (19.1316, 72.8113, "area"),
    "Colaba": (18.9067, 72.8147, "area"),
    # Religious Places
    "Siddhivinayak Temple": (19.0168, 72.8301, "temple"),
    "Haji Ali": (18.9826, 72.8089, "mosque"),
    "Mahalaxmi Temple": (18.9755, 72.8094, "temple"),
}

# Common abbreviations and variations
LOCATION_ALIASES = {
    "powai lake area": "Powai Lake",
    "juhu beach side": "Juhu Beach",
    "cooper hospital area": "Cooper Hospital",
}


class LocationMatch:
    """Represents a location match result."""

    def __init__(
        self,
        value: str,
        lat: float,
        lng: float,
        confidence: float,
        category: str,
        alternatives: list[dict] | None = None,
    ):
        self.value = value
        self.lat = lat
        self.lng = lng
        self.confidence = confidence
        self.category = category
        self.alternatives = alternatives or []

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "value": self.value,
            "lat": self.lat,
            "lng": self.lng,
            "confidence": self.confidence,
            "category": self.category,
            "alternatives": self.alternatives,
            "is_ambiguous": self.confidence < 0.6 or len(self.alternatives) > 0,
        }


# Below this a fuzzy match is a different place: at 0.5 "Wadala" matched "Dadar East" and "Mumbra"
# matched "Mumbai Central"; one-letter typos ("ghatkoper station") score above 0.9.
FUZZY_MIN_CONFIDENCE = 0.8

# Filler around a place name, removed as whole words only: as substrings they cut "station" to
# "stion" and "india" to "dia".
NOISE_WORDS_RE = re.compile(r"\b(?:near|at|in|area|ke paas|side)\b")

# Words many landmark names share. Fuzzy matching on them alone made "Govandi station" match
# "Andheri Station", so a candidate's remaining (distinctive) words must match too.
GENERIC_WORDS = frozenset({"station", "hospital", "east", "west", "temple", "lake", "beach"})

# Short forms and misspellings of these generic words are read as the word itself, so "andheri
# staion" isn't left with "staion" as a distinctive word that matches nothing.
GENERIC_ABBREVIATIONS = {"stn": "station", "hosp": "hospital"}
MISSPELLABLE_GENERIC_WORDS = ("station", "hospital")
# One dropped or swapped letter in "station" or "hospital" scores 86-93.
GENERIC_MISSPELLING_MIN_SCORE = 85

# Fuzzy matches returned: the best one plus up to three alternatives.
FUZZY_CANDIDATE_LIMIT = 4


def normalize_location(text: str) -> str:
    """
    Normalize location text for better matching.

    Args:
        text: Raw location string

    Returns:
        Normalized location string
    """
    # Convert to lowercase
    normalized = text.lower().strip()

    # Remove common words that don't help matching
    normalized = NOISE_WORDS_RE.sub(" ", normalized)

    # Clean up extra spaces
    normalized = " ".join(normalized.split())

    return normalized


def _canonical_word(word: str) -> str:
    """A short form or close misspelling of "station" or "hospital" as that word; others as is."""
    if word in GENERIC_ABBREVIATIONS:
        return GENERIC_ABBREVIATIONS[word]
    for generic in MISSPELLABLE_GENERIC_WORDS:
        if fuzz.ratio(word, generic) >= GENERIC_MISSPELLING_MIN_SCORE:
            return generic
    return word


def _distinctive(text: str) -> str:
    """The words of a normalized name that aren't shared landmark-type words."""
    return " ".join(word for word in text.split() if word not in GENERIC_WORDS)


# Normalized landmark name -> canonical name, for exact matches.
_EXACT_LANDMARKS = {normalize_location(name): name for name in MUMBAI_LANDMARKS}


def _fuzzy_candidates(normalized_text: str) -> list[tuple[str, int]]:
    """Landmarks whose distinctive words match the input's, best whole-name score first."""
    normalized_text = " ".join(_canonical_word(word) for word in normalized_text.split())
    distinctive_text = _distinctive(normalized_text)
    if not distinctive_text:
        return []
    min_score = FUZZY_MIN_CONFIDENCE * 100
    scored = []
    for name in MUMBAI_LANDMARKS:
        normalized_name = normalize_location(name)
        if fuzz.token_sort_ratio(distinctive_text, _distinctive(normalized_name)) < min_score:
            continue
        scored.append((name, fuzz.token_sort_ratio(normalized_text, normalized_name)))
    scored.sort(key=lambda match: match[1], reverse=True)
    return scored[:FUZZY_CANDIDATE_LIMIT]


def resolve_location(
    location_text: str,
    city_context: str | None = "Mumbai",
    min_confidence: float = FUZZY_MIN_CONFIDENCE,
) -> LocationMatch | None:
    """
    Resolve location text to geocoordinates using fuzzy matching.

    Args:
        location_text: Extracted location string from crisis message
        city_context: Optional city/district for context (default: Mumbai)
        min_confidence: Minimum confidence score to return (0.0-1.0)

    Returns:
        LocationMatch object with coordinates and alternatives, or None if no match

    Examples:
        >>> result = resolve_location("near andheri station")
        >>> result.value
        'Andheri Station'
        >>> result.lat
        19.1197
        >>> result.confidence
        0.95
    """
    if not location_text or not location_text.strip():
        return None

    # Normalize input
    normalized_text = normalize_location(location_text)

    # Check for exact alias match first
    if normalized_text in LOCATION_ALIASES:
        canonical_name = LOCATION_ALIASES[normalized_text]
        if canonical_name in MUMBAI_LANDMARKS:
            lat, lng, category = MUMBAI_LANDMARKS[canonical_name]
            return LocationMatch(
                value=canonical_name,
                lat=lat,
                lng=lng,
                confidence=1.0,  # Exact alias match
                category=category,
            )

    # An exact landmark name is that landmark, whatever its neighbours score
    if normalized_text in _EXACT_LANDMARKS:
        name = _EXACT_LANDMARKS[normalized_text]
        lat, lng, category = MUMBAI_LANDMARKS[name]
        return LocationMatch(value=name, lat=lat, lng=lng, confidence=1.0, category=category)

    # Fuzzy match against landmarks whose distinctive words match; top 4 for alternatives
    matches = _fuzzy_candidates(normalized_text)

    if not matches:
        return None

    # Best match
    best_name, best_score = matches[0]

    # Filter out low-confidence matches
    if best_score < (min_confidence * 100):
        return None

    # Get coordinates for best match
    lat, lng, category = MUMBAI_LANDMARKS[best_name]

    # Calculate confidence (normalize score to 0-1)
    # Fuzzy scores are 0-100, we normalize and apply scaling
    confidence = min(best_score / 100.0, 1.0)

    # Build alternatives list (if other matches are close)
    alternatives = []
    for alt_name, alt_score in matches[1:]:
        # Only include alternatives that are reasonably close
        if alt_score >= 70:  # Within 30 points of max score
            alt_lat, alt_lng, alt_category = MUMBAI_LANDMARKS[alt_name]
            alternatives.append(
                {
                    "value": alt_name,
                    "lat": alt_lat,
                    "lng": alt_lng,
                    "confidence": alt_score / 100.0,
                    "category": alt_category,
                }
            )

    # Lower confidence if there are close alternatives (ambiguity penalty)
    if alternatives and (matches[1][1] >= 80):  # Second match is very close
        confidence = confidence * 0.85  # Reduce by 15%

    return LocationMatch(
        value=best_name,
        lat=lat,
        lng=lng,
        confidence=confidence,
        category=category,
        alternatives=alternatives,
    )
