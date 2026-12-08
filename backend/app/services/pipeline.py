"""The analysis pipeline shared by preview and submit: validate, extract, geocode, score."""

from app.schemas.crisis import EntityExtraction, UrgencyAnalysis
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
