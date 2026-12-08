"""
Semantic similarity-based need type detection.

Uses SpaCy word vectors to handle synonyms and novel terms
without maintaining hardcoded keyword lists.
"""

import logging
from functools import lru_cache

from spacy.tokens import Doc

from app.services import extraction

logger = logging.getLogger(__name__)

# The "semantic fingerprint" of each need type: words whose average vector stands for it.
SEED_TEXTS = {
    "medical": "ambulance doctor hospital emergency paramedic nurse injury wound bleeding",
    "food": "food meal rice bread ration hunger nutrition khana bhojan",
    "water": "water bottle drinking tanker thirsty paani jal",
    "rescue": "trapped fire rescue evacuation firefighters stuck collapsed burning",
    "shelter": "tent accommodation homeless camp roof housing",
    "transport": "vehicle bus car truck evacuation transport",
    "blankets": "blanket warm clothes clothing kambal",
}


@lru_cache(maxsize=1)
def _seed_docs() -> dict[str, Doc] | None:
    """Seed documents built once with the shared model (extraction.nlp); None without a model."""
    if extraction.nlp is None:
        return None
    return {need: extraction.nlp(text) for need, text in SEED_TEXTS.items()}


def extract_need_type_semantic(text: str, threshold: float = 0.5) -> dict | None:
    """
    Extract need type using semantic similarity.

    Handles synonyms and novel terms without keyword lists:
    - "firefighters" → rescue (even if not in keywords)
    - "paramedic" → medical (via word vectors)
    - "starving" → food (semantic similarity)

    Args:
        text: Raw crisis message text
        threshold: Minimum similarity score (0.0-1.0)

    Returns:
        Dict with need_type, confidence, method or None
    """
    seeds = _seed_docs()
    if seeds is None:
        return None

    try:
        doc = extraction.nlp(text.lower())

        # Calculate similarity to each need type seed
        scores = {}
        for need_type, seed_doc in seeds.items():
            similarity = doc.similarity(seed_doc)
            scores[need_type] = similarity

        # Find best match
        best_match = max(scores.items(), key=lambda x: x[1])

        if best_match[1] >= threshold:
            return {
                "need_type": best_match[0],
                "confidence": round(best_match[1], 2),
                "method": "semantic",
                "all_scores": {k: round(v, 2) for k, v in scores.items()},
            }

        return None

    except Exception as e:
        # Graceful degradation if semantic matching fails
        logger.warning("Semantic extraction failed: %s", e)
        return None
