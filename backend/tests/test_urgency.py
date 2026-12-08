"""
Urgency levels for the messages in the old print scripts.

The expected levels are the original authors' human judgement, copied unchanged from
`test_urgency.py` (12 cases) and `backend_verification.py` (6 cases). Where today's rules
disagree, the case is a strict xfail: Phase 4 retunes urgency against a labelled set.
"""

import pytest

from app.services.extraction import extract_entities
from app.services.urgency import URGENCY_LEVELS, calculate_urgency

RETUNE = "urgency rules retuned against the labelled set in Phase 4.4"


def level_of(text: str) -> str:
    """'U1' from 'U1 - Critical'. Uses the keyword extractor, as the old scripts did."""
    return calculate_urgency(text, extract_entities(text)).level.split()[0]


def wrong_today(*args: str) -> pytest.MarkDecorator:
    return pytest.param(*args, marks=pytest.mark.xfail(strict=True, reason=RETUNE))


# (message, acceptable levels). "U1 or U2" in the script becomes "U1|U2".
URGENCY_CASES = [
    (
        "Building collapsed. 5 people trapped unconscious. Location: Andheri East. Call 9876543210",
        "U1",
    ),
    ("Child not breathing, need doctor immediately at Cooper Hospital", "U1"),
    ("Multiple injured bleeding badly in accident near Bandra station", "U1"),
    wrong_today("Fire in building, 20 families need evacuation urgently. Malad West.", "U2"),
    wrong_today("Flood trapped 8 people on terrace, rescue needed asap +919998887776", "U2"),
    wrong_today("Need 50 blankets for 15 families affected by heavy rains. Kurla area.", "U3"),
    wrong_today("Food required for 100 people in shelter. Contact: 9876543210", "U3"),
    wrong_today("Need 10 blankets for tonight, location near Powai lake", "U4"),
    ("Looking for information about shelter availability in Mumbai", "U5"),
    ("5 injured. Malad station. 9876543210", "U1|U2"),
    ("Medical help needed. 3 children. Dadar.", "U2"),
    ("Please please help!!! We are so desperate and scared!!! Need blankets please!!!", "U4|U5"),
]


@pytest.mark.parametrize(("text", "expected"), URGENCY_CASES)
def test_urgency_level_matches_human_judgement(text: str, expected: str) -> None:
    assert level_of(text) in expected.split("|")


# backend_verification.py: (message, expected need type, expected level)
VERIFICATION_CASES = [
    ("Building collapse Kurla", "rescue", "U1"),
    ("fire bandra", "rescue", "U1"),
    ("help flood area powai", "rescue", "U1"),
    ("3 children unconscious", "medical", "U1"),
    wrong_today("50 blankets needed near Malad", "blankets", "U3"),
    pytest.param(
        "looking for water tanker info",
        None,
        "U5",
        marks=pytest.mark.xfail(strict=True, reason="information requests handled in Phase 4.4"),
    ),
]


@pytest.mark.parametrize(("text", "need", "level"), VERIFICATION_CASES)
def test_need_and_level_match_human_judgement(text: str, need: str | None, level: str) -> None:
    extraction = extract_entities(text)
    urgency = calculate_urgency(text, extraction)
    assert (extraction.need_type, urgency.level.split()[0]) == (need, level)


ALL_TEXTS = [getattr(case, "values", case)[0] for case in URGENCY_CASES]


@pytest.mark.parametrize("text", ALL_TEXTS)
def test_level_is_the_band_of_the_score(text: str) -> None:
    urgency = calculate_urgency(text, extract_entities(text))
    code = urgency.level.split()[0]
    band = max(
        (lvl for lvl in URGENCY_LEVELS.items() if urgency.score >= lvl[1]["threshold"]),
        key=lambda lvl: lvl[1]["threshold"],
    )
    assert 0 <= urgency.score <= 100
    assert code == band[0]
    assert urgency.level == f"{code} - {URGENCY_LEVELS[code]['name']}"


@pytest.mark.xfail(strict=True, reason="negation handled in Phase 4.4")
def test_negation_does_not_raise_urgency() -> None:
    text = "Need 5 blankets at Dadar, nobody is bleeding or injured"
    assert level_of(text) in {"U4", "U5"}
