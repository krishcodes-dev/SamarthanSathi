"""
Extraction on the 10 messy messages from the old `test_services.py` print script.

That script printed results without expectations, so these tests assert only what a human can
read off each message: it is accepted as a crisis message, extraction doesn't crash, and the
phone number (if there is one) is found. Need-type and location labels come in Phase 4.
"""

import pytest

from app.services.extraction import extract_entities, extract_need_types, resource_quantity
from app.services.validator import validate_crisis_message

# (message, phone number as extracted, or None if the message has none)
MESSY_MESSAGES = [
    (
        "building collapsed near govindi hospital andheri!!! need rescue team AND medical help "
        "for 15 families trapped inside call 9876543210 URGENT!!!",
        "+919876543210",
    ),
    (
        "multiple injured in accident at bandra station, need ambulance immediately, bleeding "
        "badly",
        None,
    ),
    (
        "paani ki bahut zarurat hai.. around 50 bottles chahiye near malad mandir or andheri "
        "temple pls send urgent contact ramesh 98765-43210",
        "+919876543210",
    ),
    (
        "20 families homeless after fire, need 80 blankets and food packets for tonight, "
        "location: Cooper Hospital area",
        None,
    ),
    ("several people trapped in debris near churchgate, rescue needed asap, many injured", None),
    ("5 bachche injured badly, doctor chahiye turant, Dadar station ke paas", None),
    (
        "flood in kurla west near station also dharavi affected, need food and water for "
        "hundreds of people",
        None,
    ),
    ("bahut log hungry hai, khana bhejo please, juhu beach side", None),
    (
        "stuck on terrace after flood!! primary need is RESCUE but also running out of water, "
        "8 people here at santacruz west +919998887776",
        "+919998887776",
    ),
    (
        "HELP!!! 30blankets+100 food packets wanted immediately location:::: powai lake area.. "
        "25families affected fire accident... no contact number available..",
        None,
    ),
]


@pytest.mark.parametrize("text", [m[0] for m in MESSY_MESSAGES])
def test_messy_message_passes_validation(text: str) -> None:
    assert validate_crisis_message(text) == (True, [])


@pytest.mark.parametrize(("text", "phone"), MESSY_MESSAGES)
def test_messy_message_extracts_without_crashing(text: str, phone: str | None) -> None:
    extraction = extract_entities(text)
    assert extraction.contact == phone


def test_two_location_candidates_do_not_crash() -> None:
    extraction = extract_entities(
        "The weather in Mumbai is lovely today, going to the beach at Juhu."
    )
    assert extraction.location is not None


def test_extra_location_candidates_are_flagged_not_listed() -> None:
    # Unresolved candidates have no coordinates, so they don't belong in location_alternatives
    # (a list of resolved places); the flag tells the dispatcher to check.
    # Two places outside the gazetteer (Phase 4.4 looks for a gazetteer name first, and a message
    # naming one has a single candidate).
    extraction = extract_entities("Need 10 tents at Nahur Colony, or near Tembipada if full")
    assert extraction.location_alternatives is None
    assert extraction.flags == ["multiple_location_candidates"]


def test_explicit_quantity_is_extracted() -> None:
    assert extract_entities("Need 50 blankets near Andheri station").quantity == 50


def test_keywords_match_whole_words_only() -> None:
    # "icu" is inside "difficult" and "ration" inside "operation": both used to count.
    assert extract_entities("The rescue operation is difficult").need_type == "rescue"


# Need-type rules from Phase 4.4, on sentences that aren't in the dev set.
@pytest.mark.parametrize(
    ("text", "need", "secondary"),
    [
        # Flood water is not a request for drinking water.
        ("Water has entered our ground floor, we need tents for tonight", "shelter", None),
        # A place name is not a need.
        ("Need 20 food packets near Cooper Hospital", "food", None),
        # A declined resource doesn't count.
        ("No doctor needed, just send 10 blankets", "blankets", None),
        # "the ... shelter" is a place.
        ("Send dry clothes to the school shelter in Wadala", "blankets", None),
        # Several needs: the guide's order, not keyword counts.
        ("Need food, food and more food, and one ambulance", "medical", "food"),
        # A denied injury is not a medical need; a resource is never negated.
        ("Koi zakhmi nahi hai, khana nahi mila", "food", None),
        # Missing people are rescue.
        ("My neighbour has been missing since last night", "rescue", None),
        ("We are unable to reach grandma since the storm hit Uran", "rescue", None),
        ("I am not able to reach my uncle in Karjat since morning", "rescue", None),
        ("Need a van for 6 elderly people going to their relatives", "transport", None),
    ],
)
def test_need_type_rules(text: str, need: str, secondary: str | None) -> None:
    assert extract_need_types(text)[:2] == (need, secondary)


def test_a_request_with_no_need_named_is_other() -> None:
    assert extract_entities("Please send whatever you can to Wadala").need_type == "other"


# Location rules from Phase 4.4, on sentences that aren't in the dev set.
@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("need 4 tents near kurla stn", "Kurla Station"),  # gazetteer, any case, SMS shorthand
        ("Ambulance near Cooper Hospital, man fell at Juhu", "Cooper Hospital"),  # first named
        ("Bhai Tembipada mein 30 log phase hain", "tembipada"),  # Hinglish postposition
        ("Dawai chahiye, mere papa bimar hain, Nahur Village", "Nahur Village"),  # sign-off
        ("send 5 tents to ambernath, 20 log hain", "ambernath"),  # lowercase SMS
        ("Need a bus from Dharavi to the camp near Sion Hospital", "Dharavi"),  # transport pickup
    ],
)
def test_location_rules(text: str, place: str) -> None:
    assert extract_entities(text).location == place


@pytest.mark.parametrize(
    "text",
    ["Hum 6 log hain, 3 din se paani nahi aaya", "Pain in the chest mein, doctor bhejo"],
)
def test_ordinary_words_are_not_places(text: str) -> None:
    assert extract_entities(text).location is None


# Quantity rules from the labelling guide (Phase 4.4), on sentences that aren't in the dev set.
@pytest.mark.parametrize(
    ("text", "need", "quantity"),
    [
        ("Send 3 ambulances to the market fire", "medical", 3),
        ("Need an oxygen cylinder at home", "medical", 1),  # "an" counts as 1
        ("Ek tanker bhejo, 300 log hain", "water", 1),  # units win over the head-count
        ("Khana chahiye, 45 logon ke liye", "food", 45),  # per-person need: the head-count
        ("Need medicines, 15 people have fever", "medical", None),  # not per person
        ("kambal 60 chahiye", "blankets", 60),  # number after the unit
        ("Need 6 tents and 90 blankets", "shelter", 6),  # the main need's units only
        ("Need a few blankets for the night", "blankets", None),  # vague
        ("send 12 food packts to the camp", "food", 12),  # a dropped letter in the unit
        ("Call 9820012345 for the tanker", "water", 1),  # a phone number is not a quantity
    ],
)
def test_quantity_rules(text: str, need: str, quantity: int | None) -> None:
    assert resource_quantity(text, need) == quantity
