"""
Entity extraction service for crisis messages.

Uses SpaCy NLP + custom rules to extract structured information from raw crisis text.
"""

import logging
import re

import phonenumbers
import spacy
from phonenumbers import NumberParseException

from app.schemas.crisis import EntityExtraction
from app.services.intent import NON_REQUEST_FLAG, is_non_request
from app.services.location import MUMBAI_LANDMARKS
from app.utils.text import find, normalize

logger = logging.getLogger(__name__)

# The one spaCy model in the process (about 120 MB). Every other module uses this instance.
try:
    nlp = spacy.load("en_core_web_md")
except OSError:
    logger.error("spaCy model 'en_core_web_md' not found; install requirements.txt")
    nlp = None


# Things a message asks for, by need type. Matched as whole words and never negated: "no food since
# last night" asks for food.
RESOURCE_TYPE_KEYWORDS = {
    "medical": [
        "doctor",
        "doctors",
        "ambulance",
        "ambulances",
        "medicine",
        "medicines",
        "medical",
        "hospital",
        "clinic",
        "oxygen",
        "ventilator",
        "icu",
        "insulin",
        "tablets",
        "wheelchair",
        "wheelchairs",
        "dawa",  # Hindi: medicine
        "dawai",
        "daktar",
    ],
    "food": [
        "food",
        "meal",
        "meals",
        "rice",
        "bread",
        "grain",
        "ration",
        "milk",
        "khana",  # Hindi: food
        "khaana",
        "bhojan",
        "roti",
        "dal",
        "chawal",
        "doodh",  # Hindi: milk
    ],
    "water": [
        "water",
        "drinking water",
        "tanker",
        "tankers",
        "bottle",
        "bottles",
        "paani",  # Hindi: water
        "pani",
        "jal",
    ],
    "shelter": [
        "shelter",
        "tent",
        "tents",
        "tarpaulin",
        "tarpaulins",
        "accommodation",
        "temporary housing",
        "place to stay",
        "rehne ki jagah",  # Hindi: place to stay
    ],
    "rescue": [
        "rescue",
        "fire brigade",
        "fire department",
        "firefighters",
        "evacuation",  # getting people out of danger; a plain move is transport
        "evacuate",
        "boat",  # asked for to get people out of water
        "boats",
    ],
    "transport": [
        "transport",
        "vehicle",
        "bus",
        "car",
        "truck",
        "tempo",  # small goods carrier, the usual hired vehicle in Mumbai
        "van",
        "vans",
        "shift",  # Indian English: move people or goods
        "move",
        "taken to",  # asking for people to be carried somewhere
        "take them to",
        "le jaane",  # Hindi: to take (somewhere)
    ],
    "blankets": [
        "blanket",
        "blankets",
        "warm clothes",
        "dry clothes",
        "clothing",
        "clothes",
        "kambal",  # Hindi: blanket
        "kapde",  # Hindi: clothes
    ],
    "other": [
        "sandbag",
        "sandbags",
        "sanitary",
        "soap",
        "diapers",
    ],
}

# Signs that show a need without naming a resource. Negation-aware: "no one is injured" is not a
# medical need, "the fire is out" is not a rescue.
NEED_SIGNS = {
    "medical": [
        "injured",
        "injury",
        "hurt",
        "wound",
        "bleeding",
        "khoon",  # Hindi: blood
        "zakhmi",  # Hindi: injured
        "unconscious",
        "behosh",  # Hindi: unconscious
        "not responding",
        "not waking",
        "can't wake",
        "cannot wake",
        "uth nahi",  # Hindi: can't get up / won't wake
        "breathing",
        "saans",  # Hindi: breath
        "chest",
        "stroke",
        "seizure",
        "seizures",
        "cannot speak",
        "can't speak",
        "dizzy",
        "fever",
        "bukhar",  # Hindi: fever
        "pain",
        "dard",  # Hindi: pain
        "broken",
        "fracture",
        "swollen",
        "swelling",
        "toot",  # Hindi: broken
        "sick",
        "bimar",  # Hindi: ill
        "diabetic",
        "coughing",
    ],
    "rescue": [
        "trapped",
        "stuck",
        "phase",  # Hindi: trapped
        "phasa",
        "phasi",
        "fasa",
        "fase",
        "fasi",
        "chipak",  # Hindi: stuck to (a live wire)
        "bachao",  # Hindi: save us
        "collapse",
        "collapsed",
        "caved in",
        "fire",
        "aag",  # Hindi: fire
        "smoke",
        "dhuan",  # Hindi: smoke
        "burning",
        "flood",
        "flooded",
        "flooding",
        "earthquake",
        "landslide",
        "tree fell",
        "debris",
        "rubble",
        "gas leak",
        "chemical",
        "chemicals",
        "fumes",
        "roof",  # people who climbed to safety
        "terrace",
        "chhat",
        "balcony",
        "balconies",
        "missing",  # guide: a missing person is rescue
        "can't reach",
        "not able to reach",
    ],
}

# A request that names no need is `other` (guide); low, so it is flagged unclear_need_type.
OTHER_NEED_CONFIDENCE = 0.3
# Guide: with several needs, the primary is the first in this order.
NEED_PRIORITY = ("rescue", "medical", "water", "food", "shelter", "blankets", "transport", "other")
# Water that describes a flood is not a request for drinking water: "water rising", "pani bhar
# gaya", "under water", "through the water".
FLOOD_WATER = re.compile(
    r"\b(?:flood\s*water|(?:in|through|under)\s+(?:the\s+)?water"
    r"|water\s+(?:is\s+|has\s+)?(?:rising|risen|entered|everywhere|reached|at|up\s+to|level)"
    r"|(?:pani|paani)\s+(?:\w+\s+){0,3}?(?:bhar|ghus|badh|aa\s+raha))"
)
# "the night shelter", "at the shelter": an existing place, not a request for shelter.
NAMED_SHELTER = re.compile(r"\bthe\s+(?:\w+\s+)?shelter\b")
# "No ambulance needed": a resource the message says it doesn't need.
NOT_NEEDED = re.compile(r"\bno\s+(?:\w+\s+){1,2}?(?:needed|required)\b")
# A place name is not a need: "Sion Hospital" is a location, not a medical request.
LANDMARK_NAMES = re.compile(
    r"\b(?:" + "|".join(re.escape(n.lower()) for n in MUMBAI_LANDMARKS) + r")\b"
)


def _need_text(text: str) -> str:
    """The message with place names, flood descriptions and declined resources masked out."""
    text = normalize(text)
    for pattern in (LANDMARK_NAMES, FLOOD_WATER, NOT_NEEDED, NAMED_SHELTER):
        text = pattern.sub(" | ", text)
    return text


# Quantity patterns for different contexts
QUANTITY_PATTERNS = {
    "explicit_count": [
        r"\b(\d+)\s*(?:blankets?|bottles?|packets?|bags?|units?|doses?)",
        r"(?:need|require|want)\s+(\d+)",
    ],
    "people_count": [
        r"\b(\d+)\s*(?:people|persons|individuals|victims)",
    ],
    "families_count": [
        r"\b(\d+)\s*families",
    ],
    "injured_count": [
        r"\b(\d+)\s*(?:injured|wounded|hurt|casualties)",
    ],
}

# Qualitative quantity indicators
# Vague counts reported as affected_count text, in the order they are checked.
QUALITATIVE_QUANTITIES = ("multiple", "many", "several", "few", "couple")


def extract_need_types(text: str) -> tuple[str | None, str | None, float]:
    """
    The primary and secondary need, and a confidence. Primary and secondary follow NEED_PRIORITY
    (labelling guide), not keyword counts. Confidence grows with the evidence for the primary.
    """
    text = _need_text(text)
    evidence = {
        need: find(text, RESOURCE_TYPE_KEYWORDS.get(need, []), negatable=False)
        + find(text, NEED_SIGNS.get(need, []))
        for need in NEED_PRIORITY
    }
    needs = [need for need in NEED_PRIORITY if evidence[need]]
    if not needs:
        return None, None, 0.0
    primary = needs[0]
    secondary = needs[1] if len(needs) > 1 else None
    confidence = min(0.5 + len(evidence[primary]) * 0.15, 1.0)
    return primary, secondary, confidence


def extract_quantities(text: str) -> dict:
    """
    Extract quantities with context-aware parsing.

    Returns dict with:
    - resource_quantity: int | None (explicit resource count)
    - affected_count: str | int | None (people/families affected)
    - confidence: float
    """
    result = {
        "resource_quantity": None,
        "affected_count": None,
        "confidence": 0.0,
    }

    # Extract explicit resource quantities
    resource_quantities = []
    for pattern in QUANTITY_PATTERNS["explicit_count"]:
        matches = re.findall(pattern, text, re.IGNORECASE)
        resource_quantities.extend([int(m) for m in matches])

    # Extract people counts
    people_counts = []
    for pattern in QUANTITY_PATTERNS["people_count"]:
        matches = re.findall(pattern, text, re.IGNORECASE)
        people_counts.extend([int(m) for m in matches])

    # Extract families counts (convert to affected_count as string for now)
    families_matches = re.findall(QUANTITY_PATTERNS["families_count"][0], text, re.IGNORECASE)
    if families_matches:
        result["affected_count"] = f"{families_matches[0]} families"

    # Extract injured counts
    injured_matches = re.findall(QUANTITY_PATTERNS["injured_count"][0], text, re.IGNORECASE)
    if injured_matches:
        if not result["affected_count"]:
            result["affected_count"] = f"{injured_matches[0]} injured"

    # Check for qualitative indicators
    text_lower = text.lower()
    for qualifier in QUALITATIVE_QUANTITIES:
        if qualifier in text_lower:
            if "injured" in text_lower or "wounded" in text_lower:
                result["affected_count"] = f"{qualifier} injured"
                result["confidence"] = 0.4  # Low confidence for qualitative
                return result
            elif not result["affected_count"]:
                result["affected_count"] = qualifier
                result["confidence"] = 0.3

    # Set resource quantity
    if resource_quantities:
        result["resource_quantity"] = max(resource_quantities)
        result["confidence"] = 0.9
    elif people_counts:
        # If only people count, use it as affected_count
        if not result["affected_count"]:
            result["affected_count"] = str(people_counts[0])
        result["confidence"] = 0.8

    return result


def extract_phone(text: str) -> str | None:
    """
    Extract Indian phone number from text using phonenumbers library.

    Args:
        text: Raw crisis message text

    Returns:
        Formatted phone number in E.164 format (+919876543210) or None
    """
    try:
        # Try to find Indian phone numbers
        for match in phonenumbers.PhoneNumberMatcher(text, "IN"):
            phone = phonenumbers.format_number(match.number, phonenumbers.PhoneNumberFormat.E164)
            return phone
    except NumberParseException:
        pass

    # Fallback: regex for 10-digit numbers
    pattern = r"\b(\d{10})\b"
    match = re.search(pattern, text)
    if match:
        return f"+91{match.group(1)}"

    return None


def extract_location_spacy(text: str) -> tuple[str | None, float, list[str] | None]:
    """
    Extract location using SpaCy NER + custom patterns.

    Args:
        text: Raw crisis message text

    Returns:
        Tuple of (location: str | None, confidence: float, alternatives: List[str] | None)
    """
    locations = []

    # Use SpaCy NER if available
    if nlp:
        doc = nlp(text)
        # Extract GPE (Geo-Political Entity) and LOC entities
        for ent in doc.ents:
            if ent.label_ in ["GPE", "LOC", "FAC"]:  # FAC = Facility
                locations.append(ent.text)

    # Fallback to pattern matching if SpaCy didn't find anything
    if not locations:
        location_patterns = [
            r"(?:at|near|in)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)",
            r"(?:location|address):\s*(.+?)(?:\.|,|$)",
            r"([A-Z][a-z]+\s+(?:Station|Hospital|School|Temple|Mosque|Church|Building))",
        ]

        for pattern in location_patterns:
            matches = re.findall(pattern, text)
            locations.extend(matches)

    if not locations:
        return None, 0.0, None

    # Clean and deduplicate
    locations = [loc.strip() for loc in locations]
    locations = list(dict.fromkeys(locations))  # Preserve order, remove duplicates

    # Primary location
    location = locations[0]

    # Alternatives
    alternatives = locations[1:] if len(locations) > 1 else None

    # Confidence based on source
    if nlp and any(ent.text == location for ent in nlp(text).ents):
        confidence = 0.85  # SpaCy NER is more reliable
    elif re.search(r"(?:location|address):", text, re.IGNORECASE):
        confidence = 0.9  # Explicit label
    elif re.search(r"(?:at|near|in)\s+", text, re.IGNORECASE):
        confidence = 0.75  # Has preposition
    else:
        confidence = 0.6  # Pattern matched

    return location, confidence, alternatives


def extract_entities(text: str) -> EntityExtraction:
    """
    Extract all entities from crisis message text using SpaCy + custom rules.

    Args:
        text: Raw crisis message text

    Returns:
        EntityExtraction schema with all extracted entities and confidence scores
    """
    # Extract each entity type
    primary_need, secondary_need, need_confidence = extract_need_types(text)
    quantities = extract_quantities(text)
    location, location_confidence, location_alternatives = extract_location_spacy(text)
    phone = extract_phone(text)

    # Determine which need to report as primary
    # If we have both primary and secondary, store secondary in a note
    need_type = primary_need
    flags = ["multiple_location_candidates"] if location_alternatives else []
    # A message that asks for nothing has no need (labelling guide); urgency scores it U5.
    if is_non_request(text):
        need_type = None
        flags.append(NON_REQUEST_FLAG)
    elif need_type is None:
        need_type = "other"  # guide: a request that doesn't say what is needed
        need_confidence = OTHER_NEED_CONFIDENCE

    return EntityExtraction(
        need_type=need_type,
        need_type_confidence=need_confidence if need_type else None,
        quantity=quantities.get("resource_quantity"),
        quantity_confidence=quantities.get("confidence")
        if quantities.get("resource_quantity")
        else None,
        location=location,
        location_confidence=location_confidence if location else None,
        # Other candidates are raw text without coordinates; the geocoder fills
        # location_alternatives with resolved places. Here we only flag that there were several.
        flags=flags or None,
        latitude=None,  # Will be added in geocoding phase
        longitude=None,  # Will be added in geocoding phase
        contact=phone,
        affected_count=quantities.get("affected_count"),
    )
