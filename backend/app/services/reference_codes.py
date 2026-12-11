"""Reference codes (gameplan 8.1, ADR 0030): what a reporter is given to look up their report."""

import secrets

# Crockford base32: digits and letters without I, L, O and U, so a code read out over a phone or
# copied by hand can't be misread (I/L look like 1, O like 0); U is left out, as Crockford does,
# to make accidental rude words less likely.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # pragma: allowlist secret
# 32^8 is about 1.1 * 10^12 codes. The public lookup allows 30 tries a minute per IP, so finding
# any one of a thousand stored codes (more than a demo day holds; the reset deletes them nightly)
# takes one address about 70 years of guessing on average.
CODE_CHARS = 8
# Shown as two groups of four: easier to read out and to type.
GROUP_CHARS = 4
# Read the way a person might type them: the confusable letters become the digits they look like.
CONFUSABLES = str.maketrans({"I": "1", "L": "1", "O": "0"})
# Typed separators that carry no meaning.
SEPARATORS = str.maketrans("", "", "- ")


def format_code(chars: str) -> str:
    return f"{chars[:GROUP_CHARS]}-{chars[GROUP_CHARS:]}"


def new_code() -> str:
    """A random code, as stored and shown (XXXX-XXXX). Uniqueness is the caller's check."""
    return format_code("".join(secrets.choice(ALPHABET) for _ in range(CODE_CHARS)))


def normalize(typed: str) -> str | None:
    """A typed code in its stored form, or None if it can't be one. Any case, with or without the
    dash; I and L read as 1, O as 0."""
    chars = typed.upper().translate(SEPARATORS).translate(CONFUSABLES)
    if len(chars) != CODE_CHARS or any(c not in ALPHABET for c in chars):
        return None
    return format_code(chars)
