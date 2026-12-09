"""
The labelled-message CSV (docs/nlp-labelling.md): its columns, allowed values, loading and checking.

`make eval-check FILE=...` runs this file. Messages are written for the person labelling the file,
not for a programmer: each one names the spreadsheet row, the id and what to type instead.
"""

import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.models.crisis import ResourceType
from app.services.location import MUMBAI_LANDMARKS

COLUMNS = (
    "id",
    "text",
    "source",
    "tags",
    "is_request",
    "need_type",
    "other_needs",
    "quantity",
    "affected_count",
    "location",
    "urgency",
    "notes",
)
FIXED_SOURCES = ("claude-draft", "krish", "correction")
FRIEND_SOURCE = re.compile(r"friend-[1-9][0-9]*")  # friend-1, friend-2, ...: one number per person
TAGS = (
    "english",
    "hinglish",
    "typos",
    "multi-need",
    "vague-quantity",
    "no-location",
    "negation",
    "non-request",
    "understatement",
)
NEED_TYPES = tuple(t.value for t in ResourceType)
URGENCY_LEVELS = ("U1", "U2", "U3", "U4", "U5")
NO_LOCATION = "none"  # the location cell for a message that names no place
NO_NEED = "none"  # accepted in need_type for a non-request, same as blank
YES = frozenset({"true", "yes", "y"})
NO = frozenset({"false", "no", "n"})
# Spreadsheets type lists in many ways ("hinglish, typos", "hinglish;typos"): accept all of them.
LIST_SEPARATOR = re.compile(r"[,;\s]+")
# Row 1 of the spreadsheet is the header, so the first message is on row 2.
FIRST_DATA_ROW = 2
# Gazetteer names by their lower-case form, so "andheri station" counts as "Andheri Station".
LANDMARKS_BY_KEY = {name.casefold(): name for name in MUMBAI_LANDMARKS}


@dataclass(frozen=True)
class Example:
    """One labelled message. `location` is None for `none`; `urgency` is None while unlabelled."""

    id: str
    text: str
    source: str
    tags: tuple[str, ...]
    is_request: bool
    need_type: str | None
    other_needs: tuple[str, ...]
    quantity: int | None
    affected_count: int | None
    location: str | None
    location_is_landmark: bool
    urgency: str | None
    row: int


@dataclass
class CheckResult:
    """`errors` must be fixed. `todo` maps what is still missing to the rows it is missing on."""

    examples: list[Example] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    todo: dict[str, list[str]] = field(default_factory=dict)


def _where(row: int, row_id: str) -> str:
    return f"Row {row} (id {row_id or 'blank'})"


def _split_list(value: str) -> tuple[str, ...]:
    return tuple(item for item in LIST_SEPARATOR.split(value.strip().lower()) if item)


def _parse_count(value: str, column: str, where: str, errors: list[str]) -> int | None:
    """A blank cell or a whole number above zero."""
    value = value.strip()
    if not value:
        return None
    if value.isdigit() and int(value) > 0:
        return int(value)
    errors.append(
        f"{where}: {column} is '{value}'. Type a whole number like 20, or leave it blank."
    )
    return None


def parse_row(raw: dict[str, str], row: int) -> tuple[Example | None, list[str]]:
    """Check one spreadsheet row: the example (None if any value is wrong) and the errors."""
    cell = {column: (raw.get(column) or "").strip() for column in COLUMNS}
    where = _where(row, cell["id"])
    errors: list[str] = []

    if not cell["id"]:
        errors.append(f"{where}: id is blank. Give every row an id, like dev-101.")

    source = cell["source"].lower()
    if source not in FIXED_SOURCES and not FRIEND_SOURCE.fullmatch(source):
        errors.append(
            f"{where}: source is '{cell['source']}'. Use one of: "
            f"{', '.join(FIXED_SOURCES)}, or friend-1, friend-2 and so on."
        )

    tags = _split_list(cell["tags"])
    unknown_tags = [tag for tag in tags if tag not in TAGS]
    if unknown_tags:
        errors.append(
            f"{where}: unknown tag {', '.join(repr(t) for t in unknown_tags)}. "
            f"Tags can be: {', '.join(TAGS)}."
        )

    is_request_text = cell["is_request"].lower()
    is_request = is_request_text in YES
    if is_request_text not in YES | NO:
        errors.append(f"{where}: is_request is '{cell['is_request']}'. Type yes or no.")

    need_type: str | None = cell["need_type"].lower() or None
    other_needs = _split_list(cell["other_needs"])
    if is_request:
        if need_type not in NEED_TYPES:
            errors.append(
                f"{where}: need_type is '{cell['need_type']}'. "
                f"For a request use one of: {', '.join(NEED_TYPES)}."
            )
    elif is_request_text in NO:  # an invalid is_request is reported once, above
        if need_type not in (None, NO_NEED) or other_needs:
            errors.append(
                f"{where}: this row is not a request (is_request = no), so leave need_type and "
                "other_needs blank."
            )
        need_type = None
    bad_needs = [need for need in other_needs if need not in NEED_TYPES]
    if bad_needs:
        errors.append(
            f"{where}: other_needs has {', '.join(repr(n) for n in bad_needs)}. "
            f"Use only: {', '.join(NEED_TYPES)}."
        )
    if need_type in other_needs:
        errors.append(f"{where}: other_needs repeats the main need '{need_type}'. Remove it.")

    quantity = _parse_count(cell["quantity"], "quantity", where, errors)
    affected_count = _parse_count(cell["affected_count"], "affected_count", where, errors)

    location_text = " ".join(cell["location"].split())
    location: str | None = location_text
    location_is_landmark = False
    if not location_text:
        errors.append(f"{where}: location is blank. Write none if the message names no place.")
    elif location_text.lower() == NO_LOCATION:
        location = None
    elif location_text.casefold() in LANDMARKS_BY_KEY:
        location = LANDMARKS_BY_KEY[location_text.casefold()]
        location_is_landmark = True

    urgency: str | None = cell["urgency"].upper() or None
    if urgency is not None and urgency not in URGENCY_LEVELS:
        errors.append(
            f"{where}: urgency is '{cell['urgency']}'. Type one of U1, U2, U3, U4, U5 "
            "(see docs/nlp-labelling.md)."
        )

    if errors:
        return None, errors
    example = Example(
        id=cell["id"],
        text=cell["text"],
        source=source,
        tags=tags,
        is_request=is_request,
        need_type=need_type,
        other_needs=other_needs,
        quantity=quantity,
        affected_count=affected_count,
        location=location,
        location_is_landmark=location_is_landmark,
        urgency=urgency,
        row=row,
    )
    return example, []


def _same_text(text: str) -> str:
    """Two messages that differ only in case or spacing count as the same message."""
    return " ".join(text.casefold().split())


def check_rows(header: list[str], rows: list[dict[str, str]]) -> CheckResult:
    """Check a whole file: header, every row, duplicate ids and duplicate texts."""
    result = CheckResult()
    missing = [column for column in COLUMNS if column not in header]
    extra = [column for column in header if column not in COLUMNS]
    if missing:
        result.errors.append(f"The header row is missing these columns: {', '.join(missing)}.")
    if extra:
        result.errors.append(
            f"The header row has columns that don't belong: {', '.join(extra)}. "
            f"The columns are: {', '.join(COLUMNS)}."
        )
    if missing or extra:
        return result

    first_row_of_id: dict[str, int] = {}
    first_row_of_text: dict[str, int] = {}
    for index, raw in enumerate(rows):
        row = index + FIRST_DATA_ROW
        row_id = (raw.get("id") or "").strip()
        text = (raw.get("text") or "").strip()
        if row_id:
            if row_id in first_row_of_id:
                result.errors.append(
                    f"{_where(row, row_id)}: the id is already used on row "
                    f"{first_row_of_id[row_id]}. Every id must be different."
                )
            first_row_of_id.setdefault(row_id, row)
        if not text:
            result.todo.setdefault("Message text still to write", []).append(f"{row} ({row_id})")
            continue
        key = _same_text(text)
        if key in first_row_of_text:
            result.errors.append(
                f"{_where(row, row_id)}: the same message is already on row "
                f"{first_row_of_text[key]}. Delete one of them, or change it."
            )
        first_row_of_text.setdefault(key, row)

        example, errors = parse_row(raw, row)
        result.errors.extend(errors)
        if example is None:
            continue
        result.examples.append(example)
        if example.urgency is None:
            result.todo.setdefault("Urgency still to label", []).append(f"{row} ({row_id})")
    return result


def check_file(path: Path) -> CheckResult:
    """Read and check a labelled CSV. Accepts UTF-8 with or without the BOM spreadsheets add."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = [column.strip() for column in reader.fieldnames or []]
        reader.fieldnames = header
        return check_rows(header, list(reader))


def format_result(result: CheckResult) -> str:
    """The checker's report, in plain words."""
    lines: list[str] = []
    if result.errors:
        lines.append(f"{len(result.errors)} problem(s) to fix:")
        lines.extend(f"  - {error}" for error in result.errors)
    for what, rows in result.todo.items():
        lines.append(f"{what} on {len(rows)} row(s): {', '.join(rows)}")
    if not result.errors:
        lines.append(f"No problems found. {len(result.examples)} message(s) checked.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        sys.stdout.write("Usage: make eval-check FILE=path/to/file.csv\n")
        return 2
    path = Path(argv[0])
    if not path.is_file():
        sys.stdout.write(f"No file at {path}.\n")
        return 2
    result = check_file(path)
    sys.stdout.write(format_result(result) + "\n")
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
