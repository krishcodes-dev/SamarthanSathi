"""
The WhatsApp channel (gameplan 8.4, ADR 0034): Meta's Cloud API on the test number.

- `WhatsAppTransport` sends a text through the Graph API. The access token goes in the
  Authorization header, never in a URL; failures are described in plain words.
- `signature_ok` checks X-Hub-Signature-256 on the raw body before anything is parsed.
- `handle_payload` walks every entry, change and message of one webhook POST and turns each
  message into intake (a report), a reply (help, status, anything that isn't text) or nothing
  (a reaction, a status update about our own messages). Handled inline: the POST answers 200 only
  once every message in it is stored, and Meta retries anything else (for up to 7 days).

The sender is the phone number (`from`) whenever a message has one, and Meta's business-scoped
user id (BSUID, `from_user_id`) only when it doesn't (a user with a username and no visible
number). The test number refuses replies addressed to a BSUID with 131030: its list holds phone
numbers (ADR 0034, amendment). Nothing else about a sender is kept: no name, no username.
"""

import hashlib
import hmac
import logging
import re
from typing import Literal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import whatsapp_sender_limit
from app.models.crisis import Channel
from app.services.conversation import over_limit, reply, status_answer, too_old
from app.services.intake import InboundText, MessageConflict, intake
from app.services.outbox import Refused, Retry, SendResult, Sent
from app.services.pipeline import InvalidMessage
from app.services.reporter_messages import edit_not_read, help_text, not_a_need, text_only

logger = logging.getLogger(__name__)

# The Graph API version every call names: the current one in Meta's changelog (v27.0, introduced
# 2026-11-04). Meta supports a version for about two years; move it on deliberately.
GRAPH_API_VERSION = "v27.0"
# Where Meta posts updates and verifies the callback, under the API's prefix.
WEBHOOK_PATH = "/channels/whatsapp/webhook"
# A send that takes longer is retried by the outbox. Well under its claim lease (2 minutes).
SEND_TIMEOUT_SECONDS = 10.0
SIGNATURE_PREFIX = "sha256="

# Meta's error codes (Cloud API error codes page), by what the outbox should do with them.
# Temporary, or a rate limit: try again later.
RETRY_CODES = {
    1: "WhatsApp had a temporary error (code 1).",
    2: "WhatsApp is temporarily unavailable (code 2).",
    4: "WhatsApp asked to slow down (code 4).",
    80007: "WhatsApp asked to slow down (code 80007).",
    130429: "WhatsApp asked to slow down (code 130429).",
    131000: "WhatsApp had an unknown error (code 131000).",
    131016: "WhatsApp is temporarily unavailable (code 131016).",
    131056: "Too many messages to this reporter just now (code 131056).",
    133004: "WhatsApp is temporarily unavailable (code 133004).",
}
# Won't change on a retry: fail at once, in plain words.
REFUSED_CODES = {
    131047: "Outside WhatsApp's 24-hour reply window.",
    # Not on the current error-codes page; the test number's documented refusal for a recipient
    # who isn't one of its 5 numbers.
    131030: "This number isn't on the test number's list.",
    0: "WhatsApp refused the access token.",
    190: "WhatsApp refused the access token: it has expired.",
    3: "The access token lacks a permission WhatsApp needs.",
    10: "The access token lacks a permission WhatsApp needs.",
    100: "WhatsApp refused a parameter of the message.",
    131008: "WhatsApp refused a parameter of the message.",
    131009: "WhatsApp refused a parameter of the message.",
    131026: "WhatsApp couldn't deliver to this number.",
    131048: "WhatsApp is limiting this number after blocks or spam reports.",
}
# Graph's permission errors: 200 to 299.
PERMISSION_CODES = range(200, 300)

# Whole messages read as requests, in any case. WhatsApp has no commands.
HELP_WORDS = {"help", "start"}
STATUS_PATTERN = re.compile(r"status(?:\s+(?P<code>\S.*))?", re.IGNORECASE)
# Message types that get no reply: a reaction, a deleted message, a system notice (a number
# change), an error placeholder.
SILENT_TYPES = {"reaction", "revoke", "system", "errors"}

Handled = Literal["ignored", "report", "redelivery", "reply", "limited"]


class WhatsAppTransport:
    """The Graph API's messages endpoint for one phone number id, through one httpx client."""

    def __init__(
        self, token: str, phone_number_id: str, base_url: str, client: httpx.AsyncClient
    ) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}
        self._url = f"{base_url.rstrip('/')}/{GRAPH_API_VERSION}/{phone_number_id}/messages"
        self._client = client

    async def send(self, to: str, text: str) -> SendResult:
        """A plain text, no link preview. A BSUID goes in `recipient`, a phone number in `to`."""
        payload: dict = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "type": "text",
            "text": {"body": text, "preview_url": False},
            **({"recipient": to} if is_bsuid(to) else {"to": to}),
        }
        try:
            response = await self._client.post(
                self._url, json=payload, headers=self._headers, timeout=SEND_TIMEOUT_SECONDS
            )
        except httpx.TimeoutException:
            return Retry("WhatsApp didn't answer in time.")
        except httpx.HTTPError:
            return Retry("Couldn't reach WhatsApp.")
        try:
            body = response.json()
        except ValueError:
            body = {}
        return result_of(response.status_code, body if isinstance(body, dict) else {})


def is_bsuid(sender: str) -> bool:
    """A business-scoped user id ("US.1349…"): a country code and a period. A phone number has no
    period."""
    return "." in sender


def result_of(status_code: int, body: dict) -> SendResult:
    """Meta's answer as the outbox reads it. By error code first; the HTTP status when the code
    is one this doesn't know."""
    if 200 <= status_code < 300:
        return Sent()
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code")
    if code in RETRY_CODES:
        return Retry(RETRY_CODES[code])
    if code in REFUSED_CODES:
        return Refused(REFUSED_CODES[code])
    if isinstance(code, int) and code in PERMISSION_CODES:
        return Refused(REFUSED_CODES[10])
    if status_code == 429 or status_code >= 500:
        return Retry(f"WhatsApp had an error ({status_code}).")
    # By its code only: Meta's own words could repeat what it was sent, the token included, and
    # this reason is stored and shown on the request page.
    return Refused(f"WhatsApp refused it (code {code})." if code else "WhatsApp refused it.")


def signature_ok(body: bytes, header: str | None, app_secret: str) -> bool:
    """X-Hub-Signature-256: "sha256=" and the HMAC-SHA256 of the raw body with the app secret,
    compared in constant time. The raw bytes: a re-serialised body wouldn't match."""
    if header is None or not header.startswith(SIGNATURE_PREFIX):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header.removeprefix(SIGNATURE_PREFIX).encode(), expected.encode())


def verify_ok(mode: str | None, token: str | None, verify_token: str) -> bool:
    """Meta's webhook verification: hub.mode=subscribe with the verify token, in constant time."""
    if mode != "subscribe" or token is None:
        return False
    return hmac.compare_digest(token.encode(), verify_token.encode())


def sent_at(timestamp: object) -> int | None:
    """Meta's timestamp ("1765500000", Unix seconds as text) as a number; None if it isn't one."""
    return int(timestamp) if isinstance(timestamp, str) and timestamp.isdigit() else None


def messages_of(payload: object, phone_number_id: str) -> list[dict]:
    """Every message in one webhook POST to this number: all entries, changes and messages.
    Status updates about our own messages, other numbers and other fields are left out."""
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return []
    found = []
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            value = (change or {}).get("value") or {}
            if change.get("field") != "messages" or not isinstance(value, dict):
                continue
            if (value.get("metadata") or {}).get("phone_number_id") != phone_number_id:
                continue
            found.extend(m for m in value.get("messages") or [] if isinstance(m, dict))
    return found


async def handle_payload(db: AsyncSession, payload: object, phone_number_id: str) -> list[Handled]:
    """Each message of one POST, in order. Raises only when something of ours failed: Meta then
    retries the whole POST, and what was already stored is a redelivery (nothing sent twice)."""
    return [await handle_message(db, m) for m in messages_of(payload, phone_number_id)]


async def handle_message(db: AsyncSession, message: dict) -> Handled:
    # The phone number first: the test number refuses a BSUID recipient (ADR 0034, amendment).
    sender = message.get("from") or message.get("from_user_id")
    message_id = message.get("id")
    kind = message.get("type")
    if not isinstance(sender, str) or not isinstance(message_id, str) or not sender:
        return "ignored"
    if kind in SILENT_TYPES:
        return "ignored"
    if too_old(Channel.WHATSAPP, sent_at(message.get("timestamp"))):
        return "ignored"

    async def answer(text: str, key: str = f"reply:whatsapp:{message_id}") -> Handled:
        await reply(db, Channel.WHATSAPP, sender, key, text)
        return "reply"

    # Per sender (ADR 0034): over the limit nothing is stored, and the sender hears it once.
    if await over_limit(db, whatsapp_sender_limit, Channel.WHATSAPP, sender, message_id):
        return "limited"

    if kind == "edit":
        # Meta sends edits only to Coexistence numbers; if one comes, it is treated as Telegram's
        # are: not read, one answer per edited message.
        original = (message.get("edit") or {}).get("original_message_id") or message_id
        return await answer(edit_not_read(), key=f"edit:whatsapp:{original}")
    text = ((message.get("text") or {}).get("body") or "").strip() if kind == "text" else ""
    if not text:
        return await answer(text_only())  # media, a location, a contact card, …
    if text.lower() in HELP_WORDS:
        return await answer(help_text(Channel.WHATSAPP))
    if asked := STATUS_PATTERN.fullmatch(text):
        code = (asked.group("code") or "").strip()
        return await answer(await status_answer(db, Channel.WHATSAPP, sender, code))

    try:
        _, created = await intake(db, InboundText(Channel.WHATSAPP, message_id, sender, text))
    except InvalidMessage:
        return await answer(not_a_need())
    except MessageConflict:
        logger.warning("WhatsApp message arrived again with another text; the first stands")
        return "ignored"
    return "report" if created else "redelivery"
