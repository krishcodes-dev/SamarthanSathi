"""Non-request detection, on sentences that aren't in the dev set."""

import pytest

from app.services.extraction import extract_entities, is_non_request_message
from app.services.intent import NON_REQUEST_FLAG
from app.services.urgency import calculate_urgency
from app.services.validator import validate_crisis_message


@pytest.mark.parametrize(
    "text",
    [
        "What time does the Western line resume tonight?",
        "Thanks a lot to the volunteers at Sion, all good here now",
        "Forwarded: cyclone warning for the coast, stay indoors",
        "We can donate 50 bedsheets, whom should we contact?",
        "Aaj Thane mein baarish kitni hogi?",
        "Looking for information about tetanus shots",
        "Is there a flood warning for Kurla tomorrow?",  # a forecast is not the danger itself
        # 4B review: a need keyword alone doesn't make an information question, thanks or an offer
        # a request.
        "Thanks for the help at the Kurla camp yesterday, all good now",
        "Where can I find a list of open shelters in Thane?",
        "We collected 50 blankets, who should we give them to?",
        "Will there be drinking water at the Wadala camp tomorrow?",
    ],
)
def test_non_requests_are_stored_flagged_and_scored_u5(text: str) -> None:
    assert is_non_request_message(text)
    extraction = extract_entities(text)
    assert NON_REQUEST_FLAG in (extraction.flags or [])
    assert extraction.need_type is None
    assert calculate_urgency(text, extraction).level.startswith("U5")


def test_a_non_request_is_not_refused() -> None:
    assert validate_crisis_message("Thanks to the Sion volunteers, everyone is fine at our place")[
        0
    ]


@pytest.mark.parametrize(
    "text",
    [
        # Safety rule: an emergency asked as a question is a request.
        "Is anyone coming? papa saans nahi le rahe",
        "Can someone send a boat, water is at our chest",
        "Anyone near Ghatkopar? my neighbour fainted and is not waking",
        "Is the fire brigade on its way? smoke is filling the stairs",
        # An undenied danger sign is enough, whatever the shape.
        "Any info on the flood? my brother is stuck on the roof",
        # A need keyword with a request verb.
        "Can someone send water to Mankhurd, we have none left",
        # A question that asks.
        "Can you send a doctor to Parel? My uncle has a high fever",
        "Doodh mil jayega kya bachchon ke liye?",
    ],
)
def test_question_shaped_emergencies_and_needs_are_requests(text: str) -> None:
    assert not is_non_request_message(text)
    assert NON_REQUEST_FLAG not in (extract_entities(text).flags or [])
