"""
Eval metrics (docs/nlp.md, "Method"). Pure functions over gold labels and predictions; nothing here
runs the pipeline.

A rate is a dict {"hits", "n", "value"}; value is None when n is 0, so an empty slice reads n/a
instead of 0%.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.services.location import MUMBAI_LANDMARKS
from app.utils.geo import haversine_distance
from eval.dataset import TAGS, URGENCY_LEVELS, Example

LOCATION_HIT_RADIUS_KM = 1.0  # gameplan 4.3: within 1 km of the landmark counts as the right place
NO_PREDICTION = "none"  # the label for "the pipeline gave nothing" in confusion matrices
CRITICAL_GOLD = ("U1", "U2")  # life now, serious harm soon (the guide's rubric)
CRITICAL_MISS_PRED = ("U4", "U5")  # predicted low enough that a dispatcher would not act soon
# ADR 0020: an emergency is gold U1/U2, caught when predicted U1/U2; over-triage is a gold U3–U5
# message predicted U1, which takes the top of the queue from a real emergency.
EMERGENCY = ("U1", "U2")
NOT_EMERGENCY = ("U3", "U4", "U5")


@dataclass(frozen=True)
class Prediction:
    """
    What the pipeline produced for one message. `rejected` means the validator refused it (no
    request is stored); then every other field is empty and `urgency` is U5, the lowest priority,
    because a refused message gets no priority at all. `flagged_non_request` means it was stored
    with the `not_a_request` flag. Either one counts as a predicted non-request.
    """

    rejected: bool
    need_type: str | None
    quantity: int | None
    location: str | None
    coordinates: tuple[float, float] | None
    urgency: str
    flagged_non_request: bool = False

    @property
    def non_request(self) -> bool:
        return self.rejected or self.flagged_non_request


def rate(hits: int, n: int) -> dict:
    return {"hits": hits, "n": n, "value": hits / n if n else None}


def accuracy(gold: Sequence[str], pred: Sequence[str]) -> dict:
    return rate(sum(g == p for g, p in zip(gold, pred, strict=True)), len(gold))


def confusion_matrix(gold: Sequence[str], pred: Sequence[str]) -> dict[str, dict[str, int]]:
    """counts[gold][predicted], only for pairs that occur."""
    counts: dict[str, dict[str, int]] = {}
    for g, p in zip(gold, pred, strict=True):
        counts.setdefault(g, {})
        counts[g][p] = counts[g].get(p, 0) + 1
    return counts


def macro_f1(gold: Sequence[str], pred: Sequence[str]) -> float | None:
    """
    Mean F1 over the classes that occur in the gold labels. A prediction of a class with no gold
    support (including NO_PREDICTION) still costs the gold class its recall, and a wrong guess of
    a gold class costs that class its precision.
    """
    classes = sorted(set(gold))
    if not classes:
        return None
    scores = []
    for c in classes:
        tp = sum(g == c and p == c for g, p in zip(gold, pred, strict=True))
        fp = sum(g != c and p == c for g, p in zip(gold, pred, strict=True))
        fn = sum(g == c and p != c for g, p in zip(gold, pred, strict=True))
        scores.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return sum(scores) / len(scores)


def precision_recall(gold: Sequence[bool], pred: Sequence[bool]) -> tuple[dict, dict]:
    """Precision and recall of the positive class (True)."""
    tp = sum(g and p for g, p in zip(gold, pred, strict=True))
    return rate(tp, sum(pred)), rate(tp, sum(gold))


def urgency_number(level: str) -> int:
    """'U3' or 'U3 - Medium' -> 3."""
    return int(level.strip()[1])


def within_one(gold: Sequence[str], pred: Sequence[str]) -> dict:
    close = sum(
        abs(urgency_number(g) - urgency_number(p)) <= 1 for g, p in zip(gold, pred, strict=True)
    )
    return rate(close, len(gold))


def is_critical_miss(gold: str, pred: str) -> bool:
    return gold in CRITICAL_GOLD and pred in CRITICAL_MISS_PRED


def location_hit(
    gold: str | None, pred_name: str | None, pred_coords: tuple[float, float] | None
) -> bool:
    """
    Gold is a gazetteer name or None (no place). A gazetteer gold is hit by the same name, or by
    coordinates within LOCATION_HIT_RADIUS_KM of it. None is hit only when nothing was extracted.
    """
    if gold is None:
        return pred_name is None
    if pred_name is not None and pred_name.casefold() == gold.casefold():
        return True
    if pred_coords is None:
        return False
    gold_lat, gold_lng, _category = MUMBAI_LANDMARKS[gold]
    return haversine_distance(gold_lat, gold_lng, *pred_coords) <= LOCATION_HIT_RADIUS_KM


def free_text_hit(gold: str, pred_name: str | None) -> bool:
    """A place outside the gazetteer: hit when one text contains the other, ignoring case and
    spacing. Offline this is all we can check: there are no coordinates for either side."""
    if not pred_name:
        return False
    g, p = (" ".join(s.casefold().split()) for s in (gold, pred_name))
    return g in p or p in g


def _caught(
    pairs: Sequence[tuple[Example, Prediction]], gold_in: Sequence[str], pred_in: Sequence[str]
) -> dict:
    """Of the messages whose gold level is in gold_in, how many were predicted in pred_in."""
    chosen = [p for e, p in pairs if e.urgency in gold_in]
    return rate(sum(p.urgency in pred_in for p in chosen), len(chosen))


def summarize(examples: Sequence[Example], preds: Sequence[Prediction]) -> dict:
    """Every metric for one slice of the dataset."""
    pairs = list(zip(examples, preds, strict=True))
    requests = [(e, p) for e, p in pairs if e.is_request]
    need_gold = [e.need_type or NO_PREDICTION for e, _ in requests]
    need_pred = [p.need_type or NO_PREDICTION for _, p in requests]
    known_places = [(e, p) for e, p in requests if e.location is None or e.location_is_landmark]
    free_places = [
        (e, p) for e, p in requests if e.location is not None and not e.location_is_landmark
    ]
    urgency_gold = [e.urgency or "" for e, _ in pairs]
    urgency_pred = [p.urgency for _, p in pairs]
    non_request_precision, non_request_recall = precision_recall(
        [not e.is_request for e, _ in pairs], [p.non_request for _, p in pairs]
    )
    critical = [(e, p) for e, p in pairs if e.urgency in CRITICAL_GOLD]
    misses = [(e, p) for e, p in critical if is_critical_miss(e.urgency or "", p.urgency)]
    return {
        "n": len(pairs),
        "need_type_accuracy": accuracy(need_gold, need_pred),
        "need_type_macro_f1": macro_f1(need_gold, need_pred),
        "need_type_confusion": confusion_matrix(need_gold, need_pred),
        "non_request_precision": non_request_precision,
        "non_request_recall": non_request_recall,
        "location_hit": rate(
            sum(location_hit(e.location, p.location, p.coordinates) for e, p in known_places),
            len(known_places),
        ),
        "location_free_text_match": rate(
            sum(free_text_hit(e.location or "", p.location) for e, p in free_places),
            len(free_places),
        ),
        "quantity_exact": rate(sum(e.quantity == p.quantity for e, p in requests), len(requests)),
        "urgency_exact": accuracy(urgency_gold, urgency_pred),
        "urgency_within_one": within_one(urgency_gold, urgency_pred),
        "urgency_confusion": confusion_matrix(urgency_gold, urgency_pred),
        "critical_miss_rate": rate(len(misses), len(critical)),
        "emergency_recall": _caught(pairs, EMERGENCY, EMERGENCY),
        "u1_recall": _caught(pairs, ("U1",), ("U1",)),
        "over_triage": _caught(pairs, NOT_EMERGENCY, ("U1",)),
        "critical_misses": [
            {
                "id": e.id,
                "gold": e.urgency,
                "predicted": p.urgency,
                "rejected": p.rejected,
                "text": e.text,
            }
            for e, p in misses
        ],
    }


def by_tag(examples: Sequence[Example], preds: Sequence[Prediction]) -> dict[str, dict]:
    """summarize() for each tag that occurs, in the order of TAGS."""
    result = {}
    for tag in TAGS:
        chosen = [i for i, e in enumerate(examples) if tag in e.tags]
        if chosen:
            result[tag] = summarize([examples[i] for i in chosen], [preds[i] for i in chosen])
    return result


def _pct(r: dict) -> str:
    return "n/a" if r["value"] is None else f"{r['value']:.0%} ({r['hits']}/{r['n']})"


def _matrix(counts: dict[str, dict[str, int]], labels: Sequence[str]) -> list[str]:
    rows = [label for label in labels if label in counts]
    cols = [label for label in labels if any(label in counts[r] for r in counts)]
    lines = [
        "| gold \\ predicted | " + " | ".join(cols) + " |",
        "|---" * (len(cols) + 1) + "|",
    ]
    for r in rows:
        cells = [str(counts[r].get(c, 0) or "·") for c in cols]
        lines.append(f"| **{r}** | " + " | ".join(cells) + " |")
    return lines


def to_markdown(report: dict) -> str:
    """The on-screen summary of a report from run.py."""
    a = report["all"]
    f1 = a["need_type_macro_f1"]
    lines = [
        f"# Eval: {report['split']} set",
        "",
        f"File `{report['file']}` (sha256 `{report['sha256'][:12]}…`), {a['n']} messages, "
        "geocoding offline.",
        "",
        "| Metric | Score |",
        "|---|---|",
        f"| Need type accuracy (requests) | {_pct(a['need_type_accuracy'])} |",
        f"| Need type macro-F1 (requests) | {'n/a' if f1 is None else f'{f1:.2f}'} |",
        f"| Non-request precision | {_pct(a['non_request_precision'])} |",
        f"| Non-request recall | {_pct(a['non_request_recall'])} |",
        f"| Location hit (gazetteer or none) | {_pct(a['location_hit'])} |",
        f"| Location text match (outside the gazetteer) | {_pct(a['location_free_text_match'])} |",
        f"| Quantity exact (requests) | {_pct(a['quantity_exact'])} |",
        f"| Urgency exact | {_pct(a['urgency_exact'])} |",
        f"| Urgency within ±1 level | {_pct(a['urgency_within_one'])} |",
        f"| **Critical-miss rate** (gold U1/U2 → U4/U5) | {_pct(a['critical_miss_rate'])} |",
        f"| Emergency recall (gold U1/U2 → U1/U2) | {_pct(a['emergency_recall'])} |",
        f"| U1 recall (gold U1 → U1) | {_pct(a['u1_recall'])} |",
        f"| Over-triage (gold U3–U5 → U1) | {_pct(a['over_triage'])} |",
        "",
        "## Critical misses",
        "",
    ]
    lines += [
        f"- `{m['id']}` gold {m['gold']} → {m['predicted']}"
        f"{' (rejected by the validator)' if m['rejected'] else ''}: {m['text']}"
        for m in a["critical_misses"]
    ] or ["None."]
    need_labels = sorted(
        {*a["need_type_confusion"], *(p for r in a["need_type_confusion"].values() for p in r)}
    )
    lines += [
        "",
        "## Need type confusion (requests)",
        "",
        *_matrix(a["need_type_confusion"], need_labels),
    ]
    lines += ["", "## Urgency confusion", "", *_matrix(a["urgency_confusion"], URGENCY_LEVELS)]
    lines += [
        "",
        "## By tag",
        "",
        "| Tag | n | Need acc | Non-req recall | Location hit | Quantity | Urgency exact | ±1 | "
        "Critical miss | Emergency recall | U1 recall | Over-triage |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for tag, s in report["by_tag"].items():
        cells = [
            s["need_type_accuracy"],
            s["non_request_recall"],
            s["location_hit"],
            s["quantity_exact"],
            s["urgency_exact"],
            s["urgency_within_one"],
            s["critical_miss_rate"],
            s["emergency_recall"],
            s["u1_recall"],
            s["over_triage"],
        ]
        lines.append(f"| {tag} | {s['n']} | " + " | ".join(_pct(c) for c in cells) + " |")
    return "\n".join(lines) + "\n"
