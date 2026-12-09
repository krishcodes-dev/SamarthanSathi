"""
Keyword matching for the NLP rules: whole words only, and aware of negation.

Every list of keywords in the services is matched through `find` / `has_any`, so a phrase counts
only as a whole word ("icu" never matches inside "difficult"). Signs of danger are also dropped
when the message denies them ("nobody is bleeding", "khoon nahi beh raha") or says they are over
("the fire is out"). Resources are matched with `negatable=False`: "no food since last night"
asks for food.
"""

import re
from collections.abc import Iterable
from functools import cache

# English negation cues, looked for in the words just before a keyword.
NEGATION_BEFORE = frozenset(
    {"not", "no", "nobody", "none", "never", "without", "isn't", "isnt", "wasn't", "aren't"}
    | {"don't", "doesn't", "didn't", "dont"}
)
# "no one" is two words; it is folded to one token before the window is read.
MULTIWORD_NEGATION = {"no one": "nobody"}
# Hindi puts the negation after the noun or verb: "koi zakhmi nahi hai", "khoon nahi beh raha".
NEGATION_AFTER = frozenset({"nahi", "nahin"})
# How far a cue reaches: "nobody is bleeding or injured" has it four words before "injured".
NEGATION_WINDOW_BEFORE = 4
# Hindi negation sits right after the word it negates, sometimes after one helper word.
NEGATION_WINDOW_AFTER = 2
# Says the danger is over, or only forecast: "the fire is out", "bleeding has stopped",
# "aag bujh gayi", "flood warning", "fire alert".
RESOLVED_AFTER = re.compile(
    r"^\W*(?:is|was|has|have)?\s*(?:out|over|stopped|under control|bujh|warning|alert|forecast)\b"
)
# Says the danger was in the past: "after the fire", "after the flood".
RESOLVED_BEFORE = re.compile(r"\bafter(?:\s+the)?\s*$")
# A negation or resolution never crosses a clause: "not bleeding, but the leg is broken".
CLAUSE_BREAK = re.compile(r"[.,;:!?]|\b(?:but|par|lekin|magar|and|aur)\b")
_WORD = re.compile(r"[a-z0-9']+")
# Below 6 letters a dropped letter makes other real words ("tents" -> "tens", "water" -> "wate").
TYPO_MIN_LENGTH = 6
# Real words that look like a keyword with a letter dropped: a chawl is a Mumbai tenement block,
# not "chawal" (rice).
NOT_TYPOS = frozenset({"chawl"})


def normalize(text: str) -> str:
    """Lower case, straight apostrophes, single spaces."""
    text = text.lower().replace("’", "'").replace("‘", "'")
    return " ".join(text.split())


def _clause_before(text: str, start: int) -> str:
    before = text[:start]
    breaks = list(CLAUSE_BREAK.finditer(before))
    return before[breaks[-1].end() :] if breaks else before


def _clause_after(text: str, end: int) -> str:
    after = text[end:]
    first = CLAUSE_BREAK.search(after)
    return after[: first.start()] if first else after


def is_negated(text: str, start: int, end: int) -> bool:
    """Whether the keyword at text[start:end] is denied or said to be over, within its clause."""
    before = _clause_before(text, start)
    after = _clause_after(text, end)
    for phrase, token in MULTIWORD_NEGATION.items():
        before = before.replace(phrase, token)
    words_before = _WORD.findall(before)[-NEGATION_WINDOW_BEFORE:]
    words_after = _WORD.findall(after)[:NEGATION_WINDOW_AFTER]
    return (
        any(w in NEGATION_BEFORE for w in words_before)
        or any(w in NEGATION_AFTER for w in words_after)
        or bool(RESOLVED_AFTER.match(after))
        or bool(RESOLVED_BEFORE.search(before))
    )


def _pattern(phrase: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])")


def typo_forms(phrase: str) -> set[str]:
    """`phrase` with one letter dropped, the commonest SMS typo; none for short or multi-word."""
    if " " in phrase or len(phrase) < TYPO_MIN_LENGTH:
        return set()
    return {phrase[:i] + phrase[i + 1 :] for i in range(len(phrase))} - NOT_TYPOS


@cache
def _typo_pattern(phrase: str) -> re.Pattern[str] | None:
    drops = typo_forms(phrase)
    if not drops:
        return None
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, drops)) + r")(?![a-z0-9])")


def find(text: str, phrases: Iterable[str], *, negatable: bool = True) -> list[str]:
    """
    The phrases that occur in `text` (already normalized) as whole words, and not negated. A word
    with one letter dropped also counts ("trappd", "bleding") for single words of 6+ letters.
    """
    found = []
    for phrase in phrases:
        patterns = [p for p in (_pattern(phrase), _typo_pattern(phrase)) if p is not None]
        matches = (m for p in patterns for m in p.finditer(text))
        if any(not negatable or not is_negated(text, m.start(), m.end()) for m in matches):
            found.append(phrase)
    return found


def has_any(text: str, phrases: Iterable[str], *, negatable: bool = True) -> bool:
    return bool(find(text, phrases, negatable=negatable))
