"""Whole-word, negation-aware keyword matching (app/utils/text.py)."""

import pytest

from app.utils.text import find, has_any, normalize


def test_whole_words_only() -> None:
    assert find("we know the address", ["now"]) == []
    assert find("send help now", ["now"]) == ["now"]
    assert find("a difficult operation", ["icu", "ration"]) == []


def test_phrases_and_case() -> None:
    text = normalize("A LIVE  WIRE is lying in the water")
    assert find(text, ["live wire", "wire"]) == ["live wire", "wire"]


@pytest.mark.parametrize(
    "text",
    [
        "nobody is trapped, we only need tents",
        "no one is badly injured",
        "she is not bleeding any more",
        "koi zakhmi nahi hai",  # Hindi: nobody is injured
        "the fire is out now",
        "the bleeding has stopped",
        "after the fire we have nowhere to sleep",
    ],
)
def test_denied_or_resolved_signs_do_not_count(text: str) -> None:
    assert not has_any(normalize(text), ["trapped", "injured", "bleeding", "zakhmi", "fire"])


def test_negation_stays_in_its_clause() -> None:
    # The cue belongs to the first clause; the second one is still a danger.
    assert find("not bleeding, but he is trapped under the car", ["bleeding", "trapped"]) == [
        "trapped"
    ]
    assert has_any("no light here and the boy is trapped", ["trapped"])


def test_resources_are_not_negated() -> None:
    # "no food" asks for food: resource words are matched with negatable=False.
    assert find("we have no food since morning", ["food"], negatable=False) == ["food"]
    assert find("khana nahi mila", ["khana"], negatable=False) == ["khana"]
    assert find("we have no food since morning", ["food"]) == []
