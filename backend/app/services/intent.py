"""
Is a message asking for help at all? (labelling guide, "Is it a request?")

A non-request is a question for information, weather or news chat, thanks, or an offer to give
help. It is stored, not refused: extraction flags it `not_a_request` (only if it also has no
undenied danger sign, see `extraction.is_non_request_message`), urgency scores it U5, and it sorts
last in the queue.
"""

from app.services.urgency import HIGH_URGENCY_KEYWORDS, LIFE_THREATENING_KEYWORDS, NON_REQUEST_FLAG
from app.utils.text import has_any, normalize

__all__ = ["NON_REQUEST_FLAG", "is_non_request"]

# Words that ask for something to be sent or done. Any of them makes the message a request.
REQUEST_VERBS = [
    "need",
    "needs",
    "needed",
    "require",
    "requires",
    "required",
    "send",
    "arrange",
    "rescue",
    "help",
    "sos",
    "chahiye",  # Hindi: is needed
    "bhejo",  # Hindi: send
    "bhejiye",
    "madad",  # Hindi: help
    "bachao",  # Hindi: save us
    "mil jayega",  # Hindi: can we get
    "milega",
]
# Signs of a message that isn't asking for help.
NON_REQUEST_CUES = [
    # Asking for information.
    "information",
    "info",
    # Weather, forecasts and news.
    "weather",
    "forecast",
    "rain",
    "baarish",  # Hindi: rain
    "mausam",  # Hindi: weather
    "tide",
    "warning",
    "forwarded",
    # Thanks.
    "thank",
    "thanks",
    "shukriya",  # Hindi: thanks
    "dhanyavad",
    # Offering help rather than asking for it.
    "donate",
    "donation",
    "volunteer",
    "collected",
]
QUESTION_MARK = "?"
# Thanks for help received: there "help" and "madad" are nouns, not a request.
THANKS = ["thank", "thanks", "shukriya", "dhanyavad"]
HELP_NOUNS = ("help", "madad")


def is_non_request(text: str) -> bool:
    """
    True when the message has a non-request cue or is a question, and asks for nothing: no request
    verb and no sign of danger. A question with a request in it ("can you send a boat?") is a
    request; so is any message that describes a danger, however it is phrased.
    """
    text = normalize(text)
    looks_like_chat = QUESTION_MARK in text or has_any(text, NON_REQUEST_CUES, negatable=False)
    if not looks_like_chat:
        return False
    verbs, high = REQUEST_VERBS, HIGH_URGENCY_KEYWORDS
    if has_any(text, THANKS, negatable=False):
        verbs = [v for v in verbs if v not in HELP_NOUNS]
        high = [k for k in high if k not in HELP_NOUNS]
    asks = has_any(text, verbs, negatable=False)
    danger = has_any(text, LIFE_THREATENING_KEYWORDS) or has_any(text, high)
    return not asks and not danger
