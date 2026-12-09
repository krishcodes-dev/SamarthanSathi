"""
Urgency scoring engine for crisis messages.

Provides explainable, feature-based urgency scoring on a 5-level scale (U1-U5).
"""

from app.schemas.crisis import EntityExtraction, UrgencyAnalysis
from app.utils.text import find, has_any, normalize

# Set by extraction on a message that asks for nothing (app/services/intent.py). Defined here, not
# imported, because intent.py imports this module's keyword lists.
NON_REQUEST_FLAG = "not_a_request"

# ===== URGENCY LEVEL DEFINITIONS =====

URGENCY_LEVELS = {
    "U1": {
        "name": "Critical",
        "threshold": 80,
        "description": "Life-threatening, immediate response required",
    },
    "U2": {
        "name": "High",
        "threshold": 60,
        "description": "Serious situation, response within 1 hour",
    },
    "U3": {
        "name": "Medium",
        "threshold": 40,
        "description": "Significant need, response within 4 hours",
    },
    "U4": {"name": "Low", "threshold": 20, "description": "Non-urgent, routine response"},
    "U5": {"name": "Minimal", "threshold": 0, "description": "Informational or low-priority"},
}


# A message that reaches scoring as a request (not flagged `not_a_request`) is at least U3: the
# labelling guide's "real hardship, help today". Only the sender saying it can wait lowers it.
REQUEST_FLOOR = URGENCY_LEVELS["U3"]["threshold"]
# The sender says it can wait (guide: U4). Believed only when nothing in the message is serious.
CAN_WAIT_CUES = ["not urgent", "no hurry", "no rush", "can wait", "by tomorrow", "next week"]
CAN_WAIT_CAP = URGENCY_LEVELS["U3"]["threshold"] - 1
# Needs that are serious on their own, so "not urgent" isn't believed for them.
SERIOUS_NEEDS = ("medical", "rescue")


# ===== KEYWORD CATEGORIES =====

# One life-threatening sign is enough for U1 with any need type.
LIFE_THREAT_POINTS = 70
# Life-threatening signs (+70 once). Grouped by why each one means a life is at risk now.
LIFE_THREATENING_KEYWORDS = [
    # Not responsive or not breathing: minutes matter.
    "unconscious",
    "unresponsive",
    "not responding",
    "not waking",
    "isn't waking",
    "isnt waking",
    "can't wake",
    "cannot wake",
    "not breathing",
    "can't breathe",
    "cannot breathe",
    "behosh",  # Hindi: unconscious
    "uth nahi",  # Hindi: won't get up / won't wake
    "saans",  # Hindi: breath; in a crisis message it names a breathing problem
    # Hindi danger phrases that carry their own negation, so the matcher must not drop them.
    "saans nahi",  # can't breathe
    "hosh nahi",  # not conscious
    "hil nahi",  # not moving
    "suffocating",
    "drowning",
    # Stroke and heart signs: treated as an emergency until a doctor says otherwise.
    "stroke",
    "heart attack",
    "chest",  # chest pain or pressure
    "seizure",
    "seizures",
    "cannot speak",
    "can't speak",
    # Oxygen-dependent patients.
    "oxygen",
    # Heavy bleeding.
    "bleeding",
    # Trapped by a collapse, fire or water.
    "trapped",
    "collapse",
    "collapsed",
    "debris",
    "rubble",
    "phase",  # Hindi: trapped ("andar phase hain")
    "phasa",
    "phasi",
    "phase hue",
    "fasa",
    "fase",
    "fasi",
    # Fire and smoke. "after the fire" and "the fire is out" are dropped by the matcher.
    "fire",
    "aag",  # Hindi: fire
    "smoke",
    "dhuan",  # Hindi: smoke
    "burning",
    # Electric shock and toxic exposure.
    "live wire",
    "electric shock",
    "current laga",  # Hindi: got an electric shock
    "bijli ke taar",  # Hindi: electric wire
    "chemical",
    "chemicals",
    "fumes",
    # Floods. "after the flood" is dropped by the matcher.
    "flood",
    # People cut off by rising water.
    "water rising",
    "rising",
    "badh raha",  # Hindi: rising
    "under water",
    # Death.
    "dying",
    "dead",
    "death",
    "critical condition",
]

# High-urgency signs (+10 each, up to 30).
HIGH_URGENCY_KEYWORDS = [
    "trapped",
    "stuck",
    "fire",
    "burning",
    "injured",
    "wounded",
    "accident",
    "emergency",
    "urgent",
    "urgently",  # whole-word matching no longer finds it inside "urgent"
    "asap",
    "immediately",
    "sos",
    "help",
    "mayday",
    "distress",
    "bachao",  # Hindi: save us
    # Cut off by water: people on high ground, or asking for a boat.
    "roof",
    "terrace",
    "chhat",  # Hindi: roof
    "balcony",
    "balconies",
    "boat",
    "boats",
    "stranded",
    "evacuation",
    # Can't move away from the danger themselves.
    "can't walk",
    "cannot walk",
    "gas leak",
]

# ===== NEED TYPE URGENCY WEIGHTS =====

# Points for the need itself, added in full (Phase 4.4: scaling them by extraction confidence
# scored worse on the dev set). Rescue and medical can reach U2 with one more sign; the rest rely
# on the request floor (U3).
NEED_TYPE_URGENCY = {
    "medical": 40,
    "rescue": 45,
    "water": 25,
    "food": 20,
    "shelter": 15,
    "blankets": 10,
    "transport": 15,
}
# Need types not in the table ("other").
DEFAULT_NEED_POINTS = 10

# Each high-urgency sign (trapped, injured, accident) adds this much, up to the cap: two signs
# lift a medical or rescue need to U2.
HIGH_URGENCY_POINTS = 10
HIGH_URGENCY_CAP = 30
# Time words ("jaldi", "right now"), vulnerable people ("baby", "elderly"), emotional words and
# an affected-count multiplier were removed in Phase 4.4: on the dev set none of them helped
# (ablation in docs/nlp.md).
# A short message about a medical or rescue need is often an understated emergency.
SHORT_MESSAGE_CHARS = 100
SHORT_CRITICAL_POINTS = 15
# A calm medical or rescue report with a place but no danger words: the same reasoning.
CALM_REPORT_POINTS = 12


def score_keywords(text: str) -> tuple[int, list[str]]:
    """Points for the danger words in the message, with reasons."""
    score = 0
    reasoning = []
    text = normalize(text)

    life = find(text, LIFE_THREATENING_KEYWORDS)
    if life:
        score += LIFE_THREAT_POINTS
        reasoning.append(f"⚠️  Life-threatening keyword: '{life[0]}' (+{LIFE_THREAT_POINTS})")

    high = find(text, HIGH_URGENCY_KEYWORDS)
    if high:
        points = min(len(high) * HIGH_URGENCY_POINTS, HIGH_URGENCY_CAP)
        score += points
        reasoning.append(f"🔴 High urgency keywords: {len(high)} found (+{points})")

    return score, reasoning


def score_need_type(need_type: str) -> tuple[int, str]:
    """Points for the need type itself."""
    points = NEED_TYPE_URGENCY.get(need_type, DEFAULT_NEED_POINTS)
    return points, f"📦 Need type: {need_type} (+{points})"


def detect_understatement(text: str, extraction: EntityExtraction) -> tuple[int, list[str]]:
    """Bonus points for a medical or rescue need reported calmly, which is often understated."""
    reasoning = []
    bonus = 0
    text = normalize(text)
    critical = extraction.need_type in SERIOUS_NEEDS

    if critical and len(text) < SHORT_MESSAGE_CHARS:
        bonus += SHORT_CRITICAL_POINTS
        reasoning.append(
            f"📊 Understated critical case: short message with a critical need "
            f"(+{SHORT_CRITICAL_POINTS})"
        )

    if critical and extraction.location and not has_any(text, HIGH_URGENCY_KEYWORDS):
        bonus += CALM_REPORT_POINTS
        reasoning.append(
            f"📊 Calm critical report: medical/rescue need with a place, no danger words "
            f"(+{CALM_REPORT_POINTS})"
        )

    return bonus, reasoning


def calculate_urgency(text: str, extraction: EntityExtraction) -> UrgencyAnalysis:
    """
    Calculate urgency score with explainable reasoning.

    Args:
        text: Raw crisis message text
        extraction: Extracted entities from message

    Returns:
        UrgencyAnalysis with score, level, reasoning, and confidence
    """
    reasoning = []
    total_score = 0

    if NON_REQUEST_FLAG in (extraction.flags or []):
        return UrgencyAnalysis(
            score=0,
            level="U5 - Minimal",
            reasoning=["Not a request for help: no action needed"],
            confidence=0.5,
            flags=None,
        )

    # 1. Keyword scoring
    keyword_score, keyword_reasoning = score_keywords(text)
    total_score += keyword_score
    reasoning.extend(keyword_reasoning)

    # 2. Need type scoring
    if extraction.need_type:
        need_score, need_reasoning = score_need_type(extraction.need_type)
        total_score += need_score
        reasoning.append(need_reasoning)

    # 3. Understatement detection
    understatement_bonus, understatement_reasoning = detect_understatement(text, extraction)
    total_score += understatement_bonus
    reasoning.extend(understatement_reasoning)

    # 4. At least U3 for a request, at most 100; at most U4 when the sender says it can wait.
    total_score = min(max(total_score, REQUEST_FLOOR), 100)
    can_wait = has_any(normalize(text), CAN_WAIT_CUES, negatable=False)
    if (
        can_wait
        and keyword_score < LIFE_THREAT_POINTS
        and extraction.need_type not in SERIOUS_NEEDS
    ):
        total_score = min(total_score, CAN_WAIT_CAP)
        reasoning.append("🕒 The sender says it can wait (capped at U4)")

    # 5. Determine urgency level
    if total_score >= URGENCY_LEVELS["U1"]["threshold"]:
        level = "U1 - Critical"
        flags = ["Immediate dispatch required"]
    elif total_score >= URGENCY_LEVELS["U2"]["threshold"]:
        level = "U2 - High"
        flags = ["Response within 1 hour required"]
    elif total_score >= URGENCY_LEVELS["U3"]["threshold"]:
        level = "U3 - Medium"
        flags = []
    elif total_score >= URGENCY_LEVELS["U4"]["threshold"]:
        level = "U4 - Low"
        flags = []
    else:
        level = "U5 - Minimal"
        flags = []

    # 6. Additional flags
    if not extraction.contact:
        flags.append("Missing contact information")
    if not extraction.location:
        flags.append("Missing location information")
    if (
        extraction.location
        and extraction.location_confidence
        and extraction.location_confidence < 0.6
    ):
        flags.append("Ambiguous location - manual verification needed")

    # 7. Calculate confidence
    # High confidence if we have good extractions
    confidence_factors = []
    if extraction.need_type and extraction.need_type_confidence:
        confidence_factors.append(extraction.need_type_confidence)
    if extraction.location and extraction.location_confidence:
        confidence_factors.append(extraction.location_confidence)
    if extraction.quantity and extraction.quantity_confidence:
        confidence_factors.append(extraction.quantity_confidence)

    if confidence_factors:
        avg_confidence = sum(confidence_factors) / len(confidence_factors)
    else:
        avg_confidence = 0.5  # Default moderate confidence

    # Final reasoning summary
    reasoning.insert(0, f"🎯 Final urgency score: {total_score}/100")

    return UrgencyAnalysis(
        score=total_score,
        level=level,
        reasoning=reasoning,
        confidence=round(avg_confidence, 2),
        flags=flags if flags else None,
    )
