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
from app.utils.text import find, normalize, typo_forms

logger = logging.getLogger(__name__)

# The one spaCy model in the process (about 120 MB). Every other module uses this instance.
try:
    nlp = spacy.load("en_core_web_md")
except OSError:
    logger.error("spaCy model 'en_core_web_md' not found; install requirements.txt")
    nlp = None


# Things a message asks for, by need type. Matched as whole words and never negated: "no food for
# two days" asks for food.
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

# Signs that show a need without naming a resource. Negation-aware: "nobody got hurt" is not a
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
        "can't reach",  # can't contact someone who was in danger: a missing person
        "cannot reach",
        "unable to reach",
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
# "the school shelter", "at the shelter": an existing place, not a request for shelter.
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


# Units of each need (guide: "the number of units to send"), as (singular, plural).
UNITS = {
    "medical": [("ambulance", "ambulances"), ("cylinder", "cylinders")]
    + [("wheelchair", "wheelchairs"), ("stretcher", "stretchers")],
    "water": [("tanker", "tankers"), ("bottle", "bottles")],
    "food": [("packet", "packets"), ("pkt", "pkts"), ("kit", "kits"), ("plate", "plates")],
    "shelter": [("tent", "tents"), ("tarpaulin", "tarpaulins")],
    "rescue": [("boat", "boats")],
    "transport": [("tempo", "tempos"), ("van", "vans"), ("bus", "buses")]
    + [("vehicle", "vehicles"), ("truck", "trucks")],
    "blankets": [("blanket", "blankets"), ("kambal", "kambal")],
    "other": [("pad", "pads"), ("sandbag", "sandbags"), ("bar", "bars")],
}
# Guide: food, water and blankets are per person, so a head-count is their quantity.
PER_PERSON_NEEDS = ("food", "water", "blankets")
# Words for people a head-count is given in: "20 logon", "80 ppl", "25 kids".
PEOPLE_WORDS = (
    "people|persons|ppl|log|logon|logo|kids|children|bachche|bachchon|bacche|women|men|patients"
)
# Number words: "a"/"an" count as 1 (guide); "ek", "do", "teen" are Hindi.
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3}
# Up to four digits: a longer number is a phone number, not a quantity.
_NUMBER = r"(\d{1,4}|" + "|".join(NUMBER_WORDS) + r")"
# "some", "a few", "lots of" make a count vague (guide: leave it blank).
_VAGUE = r"(?!(?:few|lot|lots|couple|some|bit)\b)"
# A head-count: "20 logon", "around 25 kids", "12 elderly people".
HEAD_COUNT = re.compile(rf"\b(\d{{1,4}})\s+(?:[a-z]+\s+)?(?:{PEOPLE_WORDS})\b")
# Kept for the people and injured counts behind affected_count.
QUANTITY_PATTERNS = {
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


def _unit_forms(need: str | None) -> tuple[list[str], list[str]]:
    """Every unit word of the need (all needs when None), and the singular ones."""
    pairs = [pair for n, ps in UNITS.items() if need in (None, n) for pair in ps]
    words = {w for pair in pairs for w in pair}
    words |= {t for w in list(words) for t in typo_forms(w)}
    return sorted(words, key=len, reverse=True), [one for one, _many in pairs]


def _number(token: str) -> int:
    return int(token) if token.isdigit() else NUMBER_WORDS[token]


def resource_quantity(text: str, need: str | None) -> int | None:
    """
    Units to send for the need, by the labelling guide: a number before its unit ("4 water
    tankers"), or after it ("packets 100"); a bare singular unit is one ("tanker bhejo"); for a
    per-person need with no units, the head-count; else none.
    """
    text = normalize(text)
    units, singulars = _unit_forms(need)
    unit = "(?:" + "|".join(map(re.escape, units)) + ")"
    before = re.search(rf"\b{_NUMBER}\s+{_VAGUE}(?:[a-z-]+\s+){{0,2}}?{unit}\b", text)
    if before:
        return _number(before.group(1))
    after = re.search(rf"\b{unit}\s+(\d{{1,4}})\b", text)
    if after:
        return int(after.group(1))
    if find(text, singulars, negatable=False):
        return 1
    if need in PER_PERSON_NEEDS:
        heads = HEAD_COUNT.search(text)
        return int(heads.group(1)) if heads else None
    return None


# Qualitative quantity indicators
# Vague counts reported as affected_count text, in the order they are checked.
QUALITATIVE_QUANTITIES = ("multiple", "many", "several", "few", "couple")


def _has_danger_sign(text: str) -> bool:
    """Any need or danger sign the message doesn't deny, in the unmasked text."""
    text = normalize(text)
    return any(find(text, NEED_SIGNS.get(need, [])) for need in NEED_PRIORITY)


def is_non_request_message(text: str) -> bool:
    """
    Shaped like a non-request (an information question, thanks, news or an offer, with no request
    verb; see intent.py) and with no danger sign. Safety rule: an undenied danger sign always makes
    a message a request, whatever its shape. A need keyword alone doesn't: "where can I get water
    info?" asks for nothing, "send water" does (the request verb).
    """
    return is_non_request(text) and not _has_danger_sign(text)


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


def extract_quantities(text: str, need: str | None = None) -> dict:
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

    resource = resource_quantity(text, need)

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

    if resource is not None:
        result["resource_quantity"] = resource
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


# A gazetteer name in the text is as good as an explicit address.
GAZETTEER_CONFIDENCE = 0.9
# Free text is only a guess at where the place name starts and ends.
FREE_TEXT_CONFIDENCE = 0.6
# SMS shorthand for place words: "kurla stn" is Kurla Station.
PLACE_ABBREVIATIONS = {"stn": "station", "rly": "railway"}
# Words that are never a place, though spaCy or a pattern may tag them: Hinglish verbs and SMS
# shorthand that sit where a place would ("doctor bhejo", "stuck in the bldg").
NOT_A_PLACE = frozenset(
    {"bhejo", "bhejiye", "karo", "aao", "chahiye", "hai", "hain", "pls", "plz", "bldg", "ghar"}
    | {"please", "help", "urgent", "mumbai", "india"}
    # Parts of a home or a day take the same postpositions as places: "building mein", "2 din se".
    | {"building", "floor", "lift", "basement", "camp", "camps", "railway", "din", "raat", "kids"}
)
# Hinglish puts the place before a postposition: "Tembipada mein", "Nahur station ke paas",
# "Ambernath pe", "chunabhatti se". One or two words, then an optional place noun.
HINGLISH_PLACE = re.compile(
    r"\b([a-z]+(?:\s+(?:station|camp|naka|east|west))?)\s+"
    r"(?:mein|mai|ke\s+paas|ke\s+pass|ke\s+bahar|pe|par|se)\b"
)
# English prepositions before a capitalised place: "at Tembipada", "at the Nahur Colony hall".
ENGLISH_PLACE = re.compile(
    r"\b(?:at|near|in|from|to)\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
)
# Guide: for transport the location is the pickup point: "from Tembipada to KEM Hospital".
PICKUP_PLACE = re.compile(r"\bfrom\s+(?:the\s+)?(\w+(?:\s+\w+){0,2}?)(?=\s+(?:to|till)\b|[,.]|$)")
# All-lowercase SMS: "near ghatkoper station", "to sakinaka". Not "in", which is too common.
LOWERCASE_PLACE = re.compile(
    r"\b(?:at|near|from|to)\s+([a-z]+(?:\s+(?:station|naka|east|west|hospital))?)\b"
)
# Many messages sign off with the place: "..., Ghatkopar West". Up to three words, no digits.
SIGN_OFF_PLACE = re.compile(r"[,.]\s*([A-Za-z][A-Za-z ]{2,30}?)\s*[.!]*$")
# Places in the gazetteer, longest first so "Kurla West" wins over a shorter name inside it.
_GAZETTEER = sorted(MUMBAI_LANDMARKS, key=len, reverse=True)


def _expand(text: str) -> str:
    return " ".join(PLACE_ABBREVIATIONS.get(w, w) for w in normalize(text).split())


# A word that names a need or a sign ("chest mein", "send rescue team") is not a place.
_NEED_WORDS = frozenset(
    w for table in (RESOURCE_TYPE_KEYWORDS, NEED_SIGNS) for ws in table.values() for w in ws
)


def _is_place(candidate: str) -> bool:
    words = normalize(candidate).split()
    stop_words = nlp.Defaults.stop_words if nlp else frozenset()
    return bool(words) and not any(
        w in NOT_A_PLACE or w in _NEED_WORDS or w in stop_words for w in words
    )


def _gazetteer_place(text: str) -> str | None:
    """The gazetteer place named first in the message, in any case."""
    text = _expand(text)
    hits = []
    for name in _GAZETTEER:
        match = re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", text)
        if match:
            hits.append((match.start(), -len(name), name))
    return min(hits)[2] if hits else None


def extract_location_spacy(
    text: str, need: str | None = None
) -> tuple[str | None, float, list[str] | None]:
    """
    The place the message names, its confidence, and any other candidates.

    Order (gameplan 4.4): for transport, the pickup point after "from"; then a gazetteer name
    anywhere in the message; then free text from Hinglish postpositions, English prepositions, a
    sign-off at the end, and spaCy's place entities.
    """
    if need == "transport":
        pickup = PICKUP_PLACE.search(text)
        if pickup and _is_place(pickup.group(1)):
            place = pickup.group(1)
            known = _gazetteer_place(place)
            return (
                (known, GAZETTEER_CONFIDENCE, None)
                if known
                else (place, FREE_TEXT_CONFIDENCE, None)
            )
    known = _gazetteer_place(text)
    if known:
        return known, GAZETTEER_CONFIDENCE, None

    candidates = ENGLISH_PLACE.findall(text)
    candidates += [m.group(1) for m in HINGLISH_PLACE.finditer(normalize(text))]
    candidates += [m.group(1) for m in LOWERCASE_PLACE.finditer(_expand(text))]
    candidates += SIGN_OFF_PLACE.findall(text.strip())
    if nlp:
        candidates += [e.text for e in nlp(text).ents if e.label_ in ("GPE", "LOC", "FAC")]
    places = list(dict.fromkeys(c.strip() for c in candidates if _is_place(c)))
    if not places:
        return None, 0.0, None
    return places[0], FREE_TEXT_CONFIDENCE, places[1:] or None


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
    phone = extract_phone(text)

    # Determine which need to report as primary
    # If we have both primary and secondary, store secondary in a note
    need_type = primary_need
    flags: list[str] = []
    # A message that asks for nothing has no need (labelling guide); urgency scores it U5.
    if is_non_request_message(text):
        need_type = None
        flags.append(NON_REQUEST_FLAG)
    elif need_type is None:
        need_type = "other"  # guide: a request that doesn't say what is needed
        need_confidence = OTHER_NEED_CONFIDENCE
    quantities = extract_quantities(text, need_type)
    location, location_confidence, location_alternatives = extract_location_spacy(text, need_type)
    if location_alternatives:
        flags.insert(0, "multiple_location_candidates")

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
