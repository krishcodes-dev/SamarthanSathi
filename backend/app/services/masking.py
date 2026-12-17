"""Phone numbers masked in API responses (gameplan 8.6, ADR 0031).

Applied only where a stored request leaves the API (schemas/crisis.py, MaskedRequest). Never in
storage, the pipeline or the eval: they all need the real number.
"""

import re
from typing import Any

import phonenumbers
from phonenumbers import Leniency

MASK = "•"
# Digits left visible at the end of each number: enough for a dispatcher to tell two numbers apart
# or match one a caller reads out, too few to call anyone.
VISIBLE_DIGITS = 2
# The region phonenumbers assumes for numbers without a country code: the service is in Mumbai.
REGION = "IN"
# The fewest digits in a phone number: the shortest Indian landline, without its STD code, has 8.
# phonenumbers' POSSIBLE takes shorter runs too, and a 6-digit PIN code ("400053") isn't a phone.
MIN_PHONE_DIGITS = 8
# Any other run of MIN_PHONE_DIGITS or more digits, with single spaces, dashes or dots inside:
# phone numbers phonenumbers doesn't recognise. Masking a long number that isn't a phone is
# acceptable; missing a phone number isn't.
LONG_DIGIT_RUN = re.compile(rf"\d(?:[ .-]?\d){{{MIN_PHONE_DIGITS - 1},}}")


def _number_spans(text: str) -> list[tuple[int, int]]:
    # POSSIBLE, not the default VALID: a number with a made-up or unassigned prefix is still masked.
    found = [
        (m.start, m.end)
        for m in phonenumbers.PhoneNumberMatcher(text, REGION, leniency=Leniency.POSSIBLE)
        if sum(c.isdigit() for c in m.raw_string) >= MIN_PHONE_DIGITS
    ]
    return found + [m.span() for m in LONG_DIGIT_RUN.finditer(text)]


def mask_phones(text: str | None) -> str | None:
    """Every digit of each phone number becomes MASK except its last VISIBLE_DIGITS; the rest of
    the text, separators and the + included, is unchanged."""
    if not text:
        return text
    masked: set[int] = set()
    for start, end in _number_spans(text):
        digits = [i for i in range(start, end) if text[i].isdigit()]
        masked.update(digits[:-VISIBLE_DIGITS])
    return "".join(MASK if i in masked else c for i, c in enumerate(text))


# The keys in an audit event's changes that hold text a person typed: a status change's or a stock
# change's reason, a dispatch's notes. Only these: the ids beside them (a UUID segment can be 8
# digits) and every other value are returned as stored.
TYPED_TEXT_KEYS = ("reason", "notes")


def mask_changes(changes: dict[str, Any]) -> dict[str, Any]:
    """A copy of an audit event's {before: {...}, after: {...}} with the typed text masked. A
    copy, never in place: the dict may be the stored event's own."""
    return {
        side: (
            {
                k: mask_phones(v) if k in TYPED_TEXT_KEYS and isinstance(v, str) else v
                for k, v in values.items()
            }
            if isinstance(values, dict)
            else values
        )
        for side, values in changes.items()
    }
