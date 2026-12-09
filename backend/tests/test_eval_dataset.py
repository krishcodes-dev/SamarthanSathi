"""The labelled-CSV checker."""

import csv
from pathlib import Path

import pytest

from eval.dataset import COLUMNS, check_file, check_rows, parse_row

DEV_CANDIDATES = Path(__file__).resolve().parents[1] / "eval" / "data" / "dev_candidates.csv"


def _row(**cells: str) -> dict[str, str]:
    row = {
        "id": "dev-001",
        "text": "Need 2 ambulances near Andheri station",
        "source": "claude-draft",
        "tags": "english",
        "is_request": "yes",
        "need_type": "medical",
        "other_needs": "",
        "quantity": "2",
        "affected_count": "",
        "location": "Andheri Station",
        "urgency": "U1",
        "notes": "",
    }
    return row | cells


def _write(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as f:  # with a BOM, as Excel saves it
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_valid_row() -> None:
    example, errors = parse_row(
        _row(tags="Hinglish, typos", location="andheri station", other_needs="food;water"), 2
    )
    assert errors == []
    assert example is not None
    assert example.tags == ("hinglish", "typos")
    assert example.other_needs == ("food", "water")
    assert (example.location, example.location_is_landmark) == ("Andheri Station", True)
    assert (example.is_request, example.quantity, example.urgency) == (True, 2, "U1")


def test_location_none_and_free_text() -> None:
    none_example, _ = parse_row(_row(location="None"), 2)
    assert none_example is not None and none_example.location is None
    free, _ = parse_row(_row(location="Lokhandwala  Market"), 2)
    assert free is not None
    assert (free.location, free.location_is_landmark) == ("Lokhandwala Market", False)


@pytest.mark.parametrize(
    ("cells", "message"),
    [
        ({"need_type": "medicine"}, "need_type is 'medicine'"),
        ({"source": "claude"}, "source is 'claude'"),
        ({"source": "friend-0"}, "source is 'friend-0'"),
        ({"tags": "english, sarcasm"}, "unknown tag 'sarcasm'"),
        ({"is_request": "maybe"}, "is_request is 'maybe'. Type yes or no"),
        ({"quantity": "twenty"}, "quantity is 'twenty'"),
        ({"affected_count": "0"}, "affected_count is '0'"),
        ({"location": ""}, "Write none if the message names no place"),
        ({"urgency": "U6"}, "urgency is 'U6'"),
        ({"other_needs": "medical"}, "repeats the main need 'medical'"),
        ({"other_needs": "fire"}, "other_needs has 'fire'"),
        ({"is_request": "no", "need_type": "food"}, "leave need_type and other_needs blank"),
    ],
)
def test_bad_values_name_the_row_and_the_fix(cells: dict[str, str], message: str) -> None:
    example, errors = parse_row(_row(**cells), 7)
    assert example is None
    assert len(errors) == 1
    assert errors[0].startswith("Row 7 (id dev-001): ")
    assert message in errors[0]


def test_friend_source_and_non_request() -> None:
    example, errors = parse_row(
        _row(source="friend-2", is_request="no", need_type="none", quantity=""), 2
    )
    assert errors == []
    assert example is not None and example.need_type is None and not example.is_request


def test_duplicates_blanks_and_todo() -> None:
    rows = [
        _row(),
        _row(id="dev-001", text="Another message about food at Dadar"),  # duplicate id
        _row(id="dev-003", text="need 2 AMBULANCES  near andheri station"),  # duplicate text
        _row(id="dev-004", text="", source="krish"),  # still to write
        _row(id="dev-005", text="Pani chahiye Kurla mein", urgency=""),  # still to label
    ]
    result = check_rows(list(COLUMNS), rows)
    assert len(result.errors) == 2
    assert "Row 3 (id dev-001): the id is already used on row 2" in result.errors[0]
    assert "Row 4 (id dev-003): the same message is already on row 2" in result.errors[1]
    assert result.todo == {
        "Message text still to write": ["5 (dev-004)"],
        "Urgency still to label": ["6 (dev-005)"],
    }


def test_wrong_header() -> None:
    header = [c for c in COLUMNS if c != "urgency"] + ["comments"]
    result = check_rows(header, [])
    assert result.errors == [
        "The header row is missing these columns: urgency.",
        f"The header row has columns that don't belong: comments. The columns are: "
        f"{', '.join(COLUMNS)}.",
    ]


def test_check_file_reads_a_bom(tmp_path: Path) -> None:
    result = check_file(_write(tmp_path / "set.csv", [_row()]))
    assert result.errors == [] and len(result.examples) == 1


def test_committed_candidates_have_no_errors() -> None:
    result = check_file(DEV_CANDIDATES)
    assert result.errors == []
    assert all(e.urgency is None for e in result.examples)  # Krish labels urgency
