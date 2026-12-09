"""
Hybrid extraction orchestrator.

Combines multiple extraction strategies with intelligent fallback:
1. Rule-based keywords (need type, quantity, location text, contact)
2. Hybrid geocoding (local cache + external API)
3. Contextual validation (cross-checking)

A spaCy word-vector fallback for the need type was removed in Phase 4.4: on the dev set it did no
better than the labelling guide's rule (a request that names no need is `other`).
"""

from app.schemas.crisis import EntityExtraction
from app.services.extraction import extract_entities as extract_with_keywords
from app.services.geocoding import resolve_location_hybrid


def extract_entities_hybrid(text: str) -> EntityExtraction:
    """
    Hybrid entity extraction combining multiple strategies.

    Tiered approach:
    1. Start with rule-based keyword extraction (baseline)
    2. Use hybrid geocoding for locations
    3. Cross-validate with contextual rules

    Args:
        text: Raw crisis message text

    Returns:
        EntityExtraction with extracted entities and confidence scores
    """
    # === STRATEGY 1: Rule-Based Extraction (Baseline) ===
    # Your existing keyword-based extraction
    baseline = extract_with_keywords(text)

    # === STRATEGY 2: Hybrid Geocoding ===
    # Replace simple location extraction with hybrid resolver
    if baseline.location:
        location_result = resolve_location_hybrid(baseline.location)

        # Update location fields with hybrid result
        if location_result.get("lat") and location_result.get("lng"):
            baseline.location = location_result["location_name"]
            baseline.latitude = location_result["lat"]
            baseline.longitude = location_result["lng"]
            baseline.location_confidence = location_result["confidence"]

            if location_result.get("alternatives"):
                baseline.location_alternatives = location_result["alternatives"]

            if location_result.get("flags"):
                baseline.flags = (baseline.flags or []) + location_result["flags"]

    # === STRATEGY 3: Contextual Validation & Confidence ===

    # Calculate overall confidence
    confs = [
        baseline.need_type_confidence or 0.0,
        baseline.location_confidence or 0.0,
        baseline.quantity_confidence or 0.0,
    ]
    baseline.overall_confidence = round(sum(confs) / 3.0, 2)

    # Aggregate flags
    if baseline.flags is None:
        baseline.flags = []

    if (baseline.need_type_confidence or 0.0) < 0.6:
        baseline.flags.append("unclear_need_type")
    if not baseline.contact:
        baseline.flags.append("missing_contact_info")

    return baseline


# Backward compatibility: keep same interface
def extract_entities(text: str) -> EntityExtraction:
    """
    Main entity extraction entry point.

    Now uses hybrid extraction by default.
    """
    return extract_entities_hybrid(text)
