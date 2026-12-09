"""Eval metrics on small hand-made examples. Every expected value is worked out in the comment."""

import pytest

from eval.dataset import Example
from eval.metrics import (
    Prediction,
    accuracy,
    by_tag,
    confusion_matrix,
    free_text_hit,
    is_critical_miss,
    location_hit,
    macro_f1,
    precision_recall,
    summarize,
    urgency_number,
    within_one,
)

ANDHERI_STATION = (19.1197, 72.8464)  # the gazetteer's coordinates


def test_accuracy_and_empty_slice() -> None:
    assert accuracy(["a", "b", "c", "d"], ["a", "x", "c", "x"]) == {"hits": 2, "n": 4, "value": 0.5}
    assert accuracy([], []) == {"hits": 0, "n": 0, "value": None}


def test_confusion_matrix_counts_gold_then_predicted() -> None:
    gold = ["medical", "medical", "food"]
    pred = ["medical", "none", "medical"]
    assert confusion_matrix(gold, pred) == {
        "medical": {"medical": 1, "none": 1},
        "food": {"medical": 1},
    }


def test_macro_f1_averages_gold_classes() -> None:
    # medical: tp 1, fp 0, fn 1 -> 2/3. food: tp 1, fp 1 (a medical called food), fn 0 -> 2/3.
    # water: tp 0 -> 0. The "none" prediction has no gold class, so it isn't averaged.
    # Macro-F1 = (2/3 + 2/3 + 0) / 3 = 4/9.
    gold = ["medical", "medical", "food", "water"]
    pred = ["medical", "food", "food", "none"]
    assert macro_f1(gold, pred) == pytest.approx(4 / 9)
    assert macro_f1(["food"], ["food"]) == 1.0
    assert macro_f1([], []) is None


def test_precision_recall_of_the_positive_class() -> None:
    # tp is index 0 only. Predicted positive: 2 -> precision 1/2. Gold positive: 2 -> recall 1/2.
    precision, recall = precision_recall([True, True, False, False], [True, False, True, False])
    assert (precision["value"], recall["value"]) == (0.5, 0.5)
    # Nothing predicted and nothing gold: both are n/a, not 0.
    precision, recall = precision_recall([False, False], [False, False])
    assert precision["value"] is None and recall["value"] is None


def test_urgency_number_and_within_one() -> None:
    assert urgency_number("U3") == 3
    assert urgency_number("U3 - Medium") == 3
    # |1-2| = 1 counts, |2-4| = 2 doesn't, |3-3| = 0 counts -> 2/3.
    assert within_one(["U1", "U2", "U3"], ["U2", "U4", "U3"])["hits"] == 2


@pytest.mark.parametrize(
    ("gold", "pred", "miss"),
    [
        ("U1", "U4", True),
        ("U2", "U5", True),
        ("U1", "U3", False),  # wrong, but a dispatcher would still act on U3
        ("U3", "U5", False),  # gold U3 isn't critical
    ],
)
def test_critical_miss(gold: str, pred: str, miss: bool) -> None:
    assert is_critical_miss(gold, pred) is miss


def test_location_hit_by_name_or_within_one_km() -> None:
    assert location_hit("Andheri Station", "andheri station", None)  # same name, any case
    # Govindi Hospital has exactly Andheri Station's coordinates: 0 km.
    assert location_hit("Andheri Station", "Govindi Hospital", ANDHERI_STATION)
    lat, lng = ANDHERI_STATION
    # 0.008 degrees of latitude is 0.008 * 111.19 km = 0.89 km: inside 1 km.
    assert location_hit("Andheri Station", "somewhere", (lat + 0.008, lng))
    # 0.0095 degrees is 1.06 km: outside.
    assert not location_hit("Andheri Station", "somewhere", (lat + 0.0095, lng))
    # Andheri East is about 2.5 km away (0.68 km north-south, 2.45 km east-west).
    assert not location_hit("Andheri Station", "Andheri East", (19.1136, 72.8697))
    assert not location_hit("Andheri Station", None, None)


def test_location_none_is_hit_only_when_nothing_is_extracted() -> None:
    assert location_hit(None, None, None)
    assert not location_hit(None, "Juhu", (19.1075, 72.8263))


def test_free_text_hit_is_containment_either_way() -> None:
    assert free_text_hit("Lokhandwala Market", "near  LOKHANDWALA market")
    assert free_text_hit("Lokhandwala Market, Andheri West", "Lokhandwala Market")
    assert not free_text_hit("Lokhandwala Market", "Andheri West")
    assert not free_text_hit("Lokhandwala Market", None)


def _example(
    id_: str,
    *,
    tags: tuple[str, ...],
    is_request: bool = True,
    need_type: str | None = None,
    quantity: int | None = None,
    location: str | None = None,
    landmark: bool = False,
    urgency: str,
) -> Example:
    return Example(
        id=id_,
        text=f"message {id_}",
        source="claude-draft",
        tags=tags,
        is_request=is_request,
        need_type=need_type,
        other_needs=(),
        quantity=quantity,
        affected_count=None,
        location=location,
        location_is_landmark=landmark,
        urgency=urgency,
        row=2,
    )


REJECTED = Prediction(True, None, None, None, None, "U5")
EXAMPLES = [
    _example(
        "e1",
        tags=("english",),
        need_type="medical",
        quantity=2,
        location="Andheri Station",
        landmark=True,
        urgency="U1",
    ),
    _example("e2", tags=("hinglish",), need_type="food", urgency="U3"),
    _example("e3", tags=("non-request",), is_request=False, urgency="U5"),
    _example(
        "e4",
        tags=("hinglish", "understatement"),
        need_type="rescue",
        location="Lokhandwala",
        urgency="U2",
    ),
]
PREDICTIONS = [
    Prediction(False, "medical", 2, "Andheri Station", ANDHERI_STATION, "U1"),
    Prediction(False, "water", 10, None, None, "U3"),
    REJECTED,
    REJECTED,
]


def test_summarize_by_hand() -> None:
    s = summarize(EXAMPLES, PREDICTIONS)
    # Requests e1, e2, e4: need gold medical/food/rescue, predicted medical/water/none -> 1/3.
    assert s["need_type_accuracy"]["hits"] == 1 and s["need_type_accuracy"]["n"] == 3
    # medical F1 1, food 0, rescue 0 -> 1/3.
    assert s["need_type_macro_f1"] == pytest.approx(1 / 3)
    # Non-requests: gold e3; rejected e3 and e4 -> precision 1/2, recall 1/1.
    assert s["non_request_precision"]["value"] == 0.5
    assert s["non_request_recall"]["value"] == 1.0
    # Gazetteer or none: e1 hit by name, e2 gold none and nothing extracted -> 2/2.
    assert s["location_hit"] == {"hits": 2, "n": 2, "value": 1.0}
    # Free text: e4, nothing extracted -> 0/1.
    assert s["location_free_text_match"]["value"] == 0.0
    # e1 2 = 2, e2 none vs 10, e4 none = none -> 2/3.
    assert s["quantity_exact"]["hits"] == 2
    # Urgency U1 U3 U5 U2 vs U1 U3 U5 U5: exact 3/4; within one 3/4 (U2 vs U5 is 3 apart).
    assert s["urgency_exact"]["hits"] == 3 and s["urgency_within_one"]["hits"] == 3
    # Gold U1/U2: e1, e4. e4 went to U5 -> 1/2, listed with its text.
    assert s["critical_miss_rate"] == {"hits": 1, "n": 2, "value": 0.5}
    assert [(m["id"], m["rejected"]) for m in s["critical_misses"]] == [("e4", True)]


def test_by_tag_slices_in_tag_order() -> None:
    tags = by_tag(EXAMPLES, PREDICTIONS)
    assert list(tags) == ["english", "hinglish", "non-request", "understatement"]
    # Hinglish: e2 (food -> water) and e4 (rescue -> none): 0/2.
    assert tags["hinglish"]["need_type_accuracy"]["hits"] == 0
    assert tags["hinglish"]["n"] == 2
    assert tags["understatement"]["critical_miss_rate"]["hits"] == 1


def test_emergency_recall_u1_recall_and_over_triage_by_hand() -> None:
    examples = [
        _example("a", tags=("english",), urgency="U1"),
        _example("b", tags=("english",), urgency="U1"),
        _example("c", tags=("english",), urgency="U2"),
        _example("d", tags=("english",), urgency="U3"),
        _example("e", tags=("english",), urgency="U4"),
    ]
    preds = [
        Prediction(False, None, None, None, None, level) for level in ("U1", "U2", "U3", "U1", "U4")
    ]
    s = summarize(examples, preds)
    # Gold U1/U2: a, b, c; predicted U1/U2: a, b -> 2/3.
    assert s["emergency_recall"] == {"hits": 2, "n": 3, "value": 2 / 3}
    # Gold U1: a, b; predicted U1: a -> 1/2.
    assert s["u1_recall"]["hits"] == 1 and s["u1_recall"]["n"] == 2
    # Gold U3-U5: d, e; predicted U1: d -> 1/2.
    assert s["over_triage"]["hits"] == 1 and s["over_triage"]["n"] == 2


def test_a_flagged_non_request_counts_as_predicted_non_request() -> None:
    examples = [
        _example("q", tags=("non-request",), is_request=False, urgency="U5"),
        _example("r", tags=("english",), urgency="U3"),
    ]
    preds = [
        Prediction(False, None, None, None, None, "U5", flagged_non_request=True),
        Prediction(False, "food", None, None, None, "U3"),
    ]
    s = summarize(examples, preds)
    assert s["non_request_recall"]["value"] == 1.0
    assert s["non_request_precision"]["value"] == 1.0
