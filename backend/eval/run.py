"""
`make eval SPLIT=dev FILE=...`: score the submit pipeline against a labelled CSV.

Offline and read-only: Nominatim is switched off, nothing connects to the database, and the same
file always gives the same numbers. Prints a Markdown summary and writes the full report, with every
row's prediction, to backend/eval/results/<split>-<file name>.json (gitignored: it holds message
texts). `--metrics-out` also writes the numbers alone, with no text and no rows, for committing.

The test split is sealed (gameplan 4.5): it runs only with `--expected-sha256` matching the file,
checked before any row is read.
"""

import os

# Before any app import builds settings: no message leaves the machine, whatever backend/.env says.
os.environ["GEOCODING_EXTERNAL_ENABLED"] = "false"
# Settings require a DATABASE_URL, but nothing here connects (as in scripts/export_openapi.py).
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")

import argparse  # noqa: E402  (the environment above must be set first)
import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
from dataclasses import asdict  # noqa: E402
from pathlib import Path  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.services.intent import NON_REQUEST_FLAG  # noqa: E402
from app.services.pipeline import InvalidMessage, analyze_message  # noqa: E402
from eval.dataset import check_file, format_result  # noqa: E402
from eval.metrics import Prediction, by_tag, summarize, to_markdown  # noqa: E402

RESULTS_DIR = Path(__file__).resolve().parent / "results"
SPLITS = ("dev", "test")
REJECTED_URGENCY = "U5"  # a refused message is never queued: the lowest priority there is


def predict(text: str) -> Prediction:
    """Validate, extract, resolve the location and score: what submit stores, minus corrections."""
    try:
        extraction, urgency = analyze_message(text)
    except InvalidMessage:
        return Prediction(True, None, None, None, None, REJECTED_URGENCY)
    has_coords = extraction.latitude is not None and extraction.longitude is not None
    return Prediction(
        rejected=False,
        need_type=extraction.need_type,
        quantity=extraction.quantity,
        location=extraction.location,
        coordinates=(extraction.latitude, extraction.longitude) if has_coords else None,
        urgency=urgency.level.split()[0],
        flagged_non_request=NON_REQUEST_FLAG in (extraction.flags or []),
    )


def metrics_only(report: dict) -> dict:
    """The report without message text or per-row data: safe to commit."""

    def numbers(summary: dict) -> dict:
        return {k: v for k, v in summary.items() if k != "critical_misses"}

    return {
        "split": report["split"],
        "file": report["file"],
        "sha256": report["sha256"],
        "all": numbers(report["all"]),
        "by_tag": {tag: numbers(s) for tag, s in report["by_tag"].items()},
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--split", choices=SPLITS, required=True)
    parser.add_argument("--expected-sha256", help="required for the test split")
    parser.add_argument("--metrics-out", type=Path, help="also write a metrics-only JSON here")
    parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    if get_settings().GEOCODING_EXTERNAL_ENABLED:
        raise RuntimeError("external geocoding must be off for an eval run")

    # The seal: hash the bytes and compare before anything parses a row.
    sha256 = hashlib.sha256(args.file.read_bytes()).hexdigest()
    expected = (args.expected_sha256 or "").strip().lower()
    if args.split == "test" and not expected:
        sys.stdout.write("Refusing: the test split needs EXPECTED_SHA256 (gameplan 4.5).\n")
        return 1
    if expected and expected != sha256:
        sys.stdout.write(f"Refusing: the file's sha256 is {sha256}, expected {expected}.\n")
        return 1

    checked = check_file(args.file)
    if checked.errors or checked.todo:
        sys.stdout.write("Can't score this file yet. Fix it, then run again.\n\n")
        sys.stdout.write(format_result(checked) + "\n")
        return 1

    examples = checked.examples
    preds = [predict(e.text) for e in examples]
    report = {
        "split": args.split,
        "file": args.file.name,
        "sha256": sha256,
        "all": summarize(examples, preds),
        "by_tag": by_tag(examples, preds),
        "rows": [
            {"gold": asdict(e), "predicted": asdict(p)}
            for e, p in zip(examples, preds, strict=True)
        ],
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{args.split}-{args.file.stem}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(to_markdown(report))
    sys.stdout.write(f"\nFull report: {out}\n")
    if args.metrics_out:
        args.metrics_out.write_text(json.dumps(metrics_only(report), indent=2) + "\n")
        sys.stdout.write(f"Metrics only: {args.metrics_out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
