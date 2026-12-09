"""The analysis pipeline shared by preview and submit: validate, extract, geocode, score."""

from dataclasses import dataclass

from app.schemas.crisis import EntityExtraction, SubmitCorrections, UrgencyAnalysis
from app.services.geocoding import resolve_location_hybrid
from app.services.hybrid_extraction import extract_entities
from app.services.urgency import calculate_urgency
from app.services.validator import validate_crisis_message


class InvalidMessage(ValueError):
    """The text isn't a crisis request. `reasons` lists why, for the 400 response."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def analyze_message(raw_text: str) -> tuple[EntityExtraction, UrgencyAnalysis]:
    """
    Run the whole pipeline once. Extraction resolves the location (landmarks, then Nominatim), and
    nothing resolves it again afterwards.

    Blocking: spaCy is CPU-bound and Nominatim is network I/O. Routes run this in a worker thread.
    """
    is_valid, reasons = validate_crisis_message(raw_text)
    if not is_valid:
        raise InvalidMessage(reasons)
    extraction = extract_entities(raw_text)
    return extraction, calculate_urgency(raw_text, extraction)


# Set on every corrected extraction, so the queue and Phase 4 can tell corrected requests apart.
CORRECTED_FLAG = "corrected_by_reporter"
# The corrected place couldn't be resolved: it's kept as text, with no coordinates to match on.
UNRESOLVED_CORRECTION_FLAG = "corrected_location_unresolved"
# The reporter named the need type themselves.
CORRECTED_NEED_TYPE_CONFIDENCE = 1.0


@dataclass
class Submission:
    """What submit stores: the effective analysis and, if corrected, what it replaced."""

    extraction: EntityExtraction
    urgency: UrgencyAnalysis
    original: tuple[EntityExtraction, UrgencyAnalysis] | None = None


def apply_corrections(
    raw_text: str, extraction: EntityExtraction, corrections: SubmitCorrections
) -> tuple[EntityExtraction, UrgencyAnalysis]:
    """
    Replace the corrected fields and score urgency again, since the need type feeds the score. A
    corrected location goes through the same resolver as an extracted one. Blocking (geocoding).
    """
    corrected = extraction.model_copy(deep=True)
    flags = list(corrected.flags or [])
    if corrections.need_type is not None:
        corrected.need_type = corrections.need_type.value
        corrected.need_type_confidence = CORRECTED_NEED_TYPE_CONFIDENCE
        flags = [flag for flag in flags if flag != "unclear_need_type"]
    if corrections.location is not None:
        resolved = resolve_location_hybrid(corrections.location)
        corrected.location_alternatives = None
        if resolved.get("lat") is not None and resolved.get("lng") is not None:
            corrected.location = resolved["location_name"]
            corrected.latitude = resolved["lat"]
            corrected.longitude = resolved["lng"]
            corrected.location_confidence = resolved["confidence"]
        else:
            corrected.location = corrections.location
            corrected.latitude = corrected.longitude = corrected.location_confidence = None
            flags.append(UNRESOLVED_CORRECTION_FLAG)
    corrected.flags = [*flags, CORRECTED_FLAG]
    return corrected, calculate_urgency(raw_text, corrected)


def analyze_submission(raw_text: str, corrections: SubmitCorrections | None) -> Submission:
    """The pipeline, then the reporter's corrections if any. Blocking: run it in a worker thread."""
    extraction, urgency = analyze_message(raw_text)
    if corrections is None:
        return Submission(extraction, urgency)
    corrected, corrected_urgency = apply_corrections(raw_text, extraction, corrections)
    return Submission(corrected, corrected_urgency, original=(extraction, urgency))
