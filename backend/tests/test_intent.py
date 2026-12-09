"""Non-request detection (app/services/intent.py), on sentences that aren't in the dev set."""

import pytest

from app.services.intent import is_non_request
from app.services.validator import NOT_A_REQUEST, validate_crisis_message


@pytest.mark.parametrize(
    "text",
    [
        "What time does the Western line resume tonight?",
        "Thanks a lot to the volunteers at Sion, all good here now",
        "Forwarded: cyclone warning for the coast, stay indoors",
        "We can donate 50 bedsheets, whom should we contact?",
        "Aaj Thane mein baarish kitni hogi?",
        "Looking for information about tetanus shots",
    ],
)
def test_non_requests(text: str) -> None:
    assert is_non_request(text)
    assert validate_crisis_message(text) == (False, [NOT_A_REQUEST])


@pytest.mark.parametrize(
    "text",
    [
        "Can you send a doctor to Parel? My uncle has a high fever",  # a question that asks
        "Is anyone there? Grandpa is not responding",  # a question about a danger
        "Doodh mil jayega kya bachchon ke liye?",  # Hindi: can we get milk for the kids?
        "It is raining hard and we need tarpaulins at Wadala",  # weather inside a request
        "Flood water is rising in our lane, is the road open?",
    ],
)
def test_requests_that_look_like_chat(text: str) -> None:
    assert not is_non_request(text)


def test_a_forecast_is_not_the_danger_itself() -> None:
    assert is_non_request("Is there a flood warning for Kurla tomorrow?")
