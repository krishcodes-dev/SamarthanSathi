"""
Urgency levels for the messages in the old print scripts.

The expected levels are the original authors' human judgement, copied from `test_urgency.py`
(12 cases) and `backend_verification.py` (6 cases). Five were changed in the Phase 4B review,
approved by Krish: the labelling guide wins (gameplan v1.7: his labels are ground truth), so fire
with evacuation and people trapped by a flood are U1, and a blanket request is U3. Where today's
rules disagree, the case is a strict xfail.
"""

import pytest

from app.services.extraction import extract_entities
from app.services.urgency import URGENCY_LEVELS, calculate_urgency, score_keywords

# The 4B review's safety rule: a message naming any need keyword is never a non-request, whatever
# its shape. These two old information requests name one ("shelter", "water tanker"), so they are
# now scored as requests. Values unchanged; a question for Krish in the 4B report.
SAFETY_RULE_CONFLICT = "old non-request expectation conflicts with the 4B safety rule; see report"


def level_of(text: str) -> str:
    """'U1' from 'U1 - Critical'. Uses the keyword extractor, as the old scripts did."""
    return calculate_urgency(text, extract_entities(text)).level.split()[0]


def wrong_today(*args: str | None) -> pytest.MarkDecorator:
    return pytest.param(*args, marks=pytest.mark.xfail(strict=True, reason=SAFETY_RULE_CONFLICT))


# (message, acceptable levels). "U1 or U2" in the script becomes "U1|U2".
URGENCY_CASES = [
    (
        "Building collapsed. 5 people trapped unconscious. Location: Andheri East. Call 9876543210",
        "U1",
    ),
    ("Child not breathing, need doctor immediately at Cooper Hospital", "U1"),
    ("Multiple injured bleeding badly in accident near Bandra station", "U1"),
    ("Fire in building, 20 families need evacuation urgently. Malad West.", "U1"),
    ("Flood trapped 8 people on terrace, rescue needed asap +919998887776", "U1"),
    ("Need 50 blankets for 15 families affected by heavy rains. Kurla area.", "U3"),
    ("Food required for 100 people in shelter. Contact: 9876543210", "U3"),
    ("Need 10 blankets for tonight, location near Powai lake", "U3"),
    wrong_today("Looking for information about shelter availability in Mumbai", "U5"),
    ("5 injured. Malad station. 9876543210", "U1|U2"),
    ("Medical help needed. 3 children. Dadar.", "U2"),
    ("Please please help!!! We are so desperate and scared!!! Need blankets please!!!", "U3"),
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
    ("50 blankets needed near Malad", "blankets", "U3"),
    wrong_today("looking for water tanker info", None, "U5"),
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


# "nobody is bleeding" adds nothing: the blanket request stays at U3, the request floor.
def test_negation_does_not_raise_urgency() -> None:
    text = "Need 5 blankets at Dadar, nobody is bleeding or injured"
    assert level_of(text) == "U3"


# Life-threatening signs added in Phase 4.4, on sentences that aren't in the dev set.
@pytest.mark.parametrize(
    "text",
    [
        "My aunt is behosh on the kitchen floor",
        "Uncle has chest pain and is sweating a lot",
        "A live wire has fallen on the footpath outside the school",
        "Chachi ko saans nahi aa rahi",
        "Black smoke is coming out of the godown next door",
        "Grandpa is not responding when we call him",
    ],
)
def test_life_threatening_signs(text: str) -> None:
    score, reasoning = score_keywords(text)
    assert any("Life-threatening" in r for r in reasoning)
    assert score >= 70


@pytest.mark.parametrize(
    "text",
    [
        "Nobody is trapped, we only need tents for tonight",
        "The fire is out now, the family needs clothes",
        "After the flood the shop needs cleaning supplies",
    ],
)
def test_denied_or_past_dangers_are_not_life_threatening(text: str) -> None:
    _score, reasoning = score_keywords(text)
    assert not any("Life-threatening" in r for r in reasoning)


def test_keywords_are_whole_words() -> None:
    # "know" used to count as the time-sensitive "now".
    _score, reasoning = score_keywords("We know the address of the community hall")
    assert not any("Time-sensitive" in r for r in reasoning)


def test_a_request_is_at_least_u3() -> None:
    assert level_of("Need 20 buckets at the community hall in Wadala") == "U3"


def test_can_wait_lowers_to_u4() -> None:
    assert level_of("No hurry, we need 10 plastic chairs at the school by tomorrow") == "U4"


def test_can_wait_is_not_believed_for_a_medical_need() -> None:
    assert level_of("Not urgent, but my father's heart medicines have run out, need a doctor") in {
        "U1",
        "U2",
        "U3",
    }
