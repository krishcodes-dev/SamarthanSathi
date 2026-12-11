"""
The Telegram channel (gameplan 8.3, ADR 0033): @samarthansathi_bot.

- `TelegramTransport` sends through the Bot API. The bot's token is part of every Bot API URL, so
  no log line, error or stored reason may carry a URL: failures are described in plain words and
  httpx's own request log is silenced (utils/logger.py).
- `register_webhook` points Telegram at this API at startup, in the background.
- `handle_update` turns one update into intake (a report), a reply (a command, a refused text,
  anything that isn't text) or nothing (not a private chat, an edit). Every reply is an outbox
  row keyed on the message, so a redelivered update never answers twice.

Only the chat id is kept about a sender: no name, no username. It is the reply address.
"""

import logging
from typing import Literal

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import telegram_chat_limit
from app.models.crisis import (
    Channel,
    CrisisRequest,
    InboundMessage,
    MessageKind,
    OutboundMessage,
)
from app.services import report_status
from app.services.intake import InboundText, MessageConflict, intake
from app.services.outbox import Refused, Retry, SendResult, Sent, enqueue
from app.services.pipeline import InvalidMessage
from app.services.reporter_messages import (
    DEMO_NOTICE,
    NOT_FOUND,
    edit_not_read,
    help_text,
    no_reports,
    not_a_need,
    status_line,
    text_only,
    too_many,
)

logger = logging.getLogger(__name__)

BOT_USERNAME = "samarthansathi_bot"
BOT_LINK = "https://t.me/samarthansathi_bot"
# Where Telegram posts updates, under the API's prefix (app/api/routes/telegram.py).
WEBHOOK_PATH = "/channels/telegram/webhook"
# A send that takes longer is retried by the outbox. Well under its claim lease (2 minutes).
SEND_TIMEOUT_SECONDS = 10.0
# Reports listed by /status, newest first: enough for anyone's recent reports, short in a chat.
STATUS_LIST_LIMIT = 5
# Longest reason kept from a refusal: Telegram's descriptions are a short sentence.
MAX_REASON_CHARS = 300


class TelegramError(Exception):
    """A Bot API call failed. Its message is plain words: never the URL, which holds the token."""


class TelegramTransport:
    """The Bot API, through one shared httpx client."""

    def __init__(self, token: str, base_url: str, client: httpx.AsyncClient) -> None:
        self._token = token
        self._base = base_url.rstrip("/")
        self._client = client

    async def _call(self, method: str, payload: dict) -> httpx.Response:
        # The only place the token is used. The URL never leaves this function.
        return await self._client.post(
            f"{self._base}/bot{self._token}/{method}", json=payload, timeout=SEND_TIMEOUT_SECONDS
        )

    async def send(self, to: str, text: str) -> SendResult:
        """Plain text, no parse_mode: nothing in a message is read as markup."""
        try:
            response = await self._call("sendMessage", {"chat_id": to, "text": text})
        except httpx.TimeoutException:
            return Retry("Telegram didn't answer in time.")
        except httpx.HTTPError:
            return Retry("Couldn't reach Telegram.")
        return result_of(response.status_code, _json(response))

    async def set_webhook(self, url: str, secret: str) -> None:
        payload = {
            "url": url,
            "secret_token": secret,
            # Edits too, so the bot can say it doesn't read them (gameplan v1.22).
            "allowed_updates": ["message", "edited_message"],
            # Keep what arrived while the app was down (or asleep): Telegram delivers it now.
            "drop_pending_updates": False,
        }
        try:
            response = await self._call("setWebhook", payload)
        except httpx.HTTPError as error:
            raise TelegramError(f"Couldn't reach Telegram ({type(error).__name__})") from None
        body = _json(response)
        if response.status_code != 200 or not body.get("ok"):
            description = str(body.get("description", ""))[:MAX_REASON_CHARS]
            raise TelegramError(f"Telegram refused it ({response.status_code}): {description}")


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def result_of(status_code: int, body: dict) -> SendResult:
    """What a sendMessage answer means for the outbox: sent, worth a retry, or never going to
    work (a 4xx other than 429). Reasons in plain words, for the dashboard."""
    if 200 <= status_code < 300:
        return Sent()
    if status_code == 429:
        after = (body.get("parameters") or {}).get("retry_after")
        return Retry("Telegram asked to slow down.", after=float(after) if after else None)
    if status_code >= 500:
        return Retry(f"Telegram had an error ({status_code}).")
    if status_code == 403:
        return Refused("The reporter has blocked the bot.")
    description = str(body.get("description") or "").strip()[:MAX_REASON_CHARS]
    return Refused(f"Telegram refused it: {description}" if description else "Telegram refused it.")


def webhook_url(public_api_url: str, api_prefix: str) -> str:
    return f"{public_api_url.rstrip('/')}{api_prefix}{WEBHOOK_PATH}"


async def register_webhook(transport: TelegramTransport, url: str, secret: str) -> None:
    """setWebhook at this URL (the API's own, never the Bot API's). Logs the outcome; never
    raises, so a failure can't stop the app."""
    try:
        await transport.set_webhook(url, secret)
    except TelegramError as error:
        logger.error("Telegram webhook not registered: %s", error)
        return
    logger.info("Telegram webhook registered at %s", url)


# ----- updates -----


class Chat(BaseModel):
    id: int
    type: str


class Message(BaseModel):
    message_id: int
    chat: Chat
    text: str | None = None


class Update(BaseModel):
    """The parts of an update this bot reads; everything else is ignored."""

    update_id: int
    message: Message | None = None
    edited_message: Message | None = None  # a channel post, … arrive under other keys


Handled = Literal["ignored", "report", "redelivery", "reply", "limited"]


def parse(update: object) -> tuple[Message, bool] | None:
    """The private-chat message in this update and whether it is an edit, or None for anything
    the bot ignores: a group, a channel, or something that isn't an update at all."""
    try:
        parsed = Update.model_validate(update)
    except ValidationError:
        return None
    message, edited = (parsed.message, False) if parsed.message else (parsed.edited_message, True)
    if message is None or message.chat.type != "private":
        return None
    return message, edited


def command(text: str) -> tuple[str, str] | None:
    """('/status', 'K7M2-9QXA') for "/status@samarthansathi_bot K7M2-9QXA"; None if not a
    command."""
    if not text.startswith("/"):
        return None
    head, _, rest = text.strip().partition(" ")
    name, _, bot = head.partition("@")
    if bot and bot.lower() != BOT_USERNAME:
        return None  # for another bot: read as text
    return name.lower(), rest.strip()


async def handle_update(db: AsyncSession, update: object) -> Handled:
    """Act on one update. Raises only when something of ours failed, so Telegram retries then."""
    parsed_update = parse(update)
    if parsed_update is None:
        return "ignored"
    message, edited = parsed_update
    chat = str(message.chat.id)
    external_id = f"{chat}:{message.message_id}"

    async def reply(text: str, key_prefix: str = "reply") -> Handled:
        if DEMO_NOTICE not in text and not await db.scalar(
            select(OutboundMessage.id)
            .where(OutboundMessage.channel == Channel.TELEGRAM)
            .where(OutboundMessage.recipient == chat)
            .limit(1)
        ):
            text = f"{text}\n\n{DEMO_NOTICE}"  # the first thing this chat hears from the bot
        await enqueue(
            db,
            key=f"{key_prefix}:telegram:{external_id}",
            channel=Channel.TELEGRAM,
            recipient=chat,
            kind=MessageKind.REPLY,
            text=text,
        )
        await db.commit()
        return "reply"

    # Per sender (ADR 0033): over the limit nothing is stored, and the chat hears it once a window.
    count = telegram_chat_limit.tally(chat)
    if count > telegram_chat_limit.limit:
        if count == telegram_chat_limit.limit + 1:
            await reply(too_many(), key_prefix="limit")
        return "limited"

    if edited:
        # Not read as a report: which text would win is a rule a demo doesn't need. One answer per
        # message (the key), however often it is edited or the edit redelivered.
        return await reply(edit_not_read(), key_prefix="edit")
    if message.text is None or not message.text.strip():
        return await reply(text_only())
    parsed = command(message.text)
    if parsed is not None:
        name, argument = parsed
        if name == "/status":
            return await reply(await status_answer(db, chat, argument))
        return await reply(help_text())  # /start, /help, and any command it doesn't know

    try:
        _, created = await intake(
            db, InboundText(Channel.TELEGRAM, external_id, chat, message.text.strip())
        )
    except InvalidMessage:
        return await reply(not_a_need())
    except MessageConflict:
        # The same message id with another text: an edit Telegram sent as a new message. The first
        # text stands; nothing to say.
        logger.warning("Telegram message %s arrived again with another text", external_id)
        return "ignored"
    return "report" if created else "redelivery"


async def status_answer(db: AsyncSession, chat: str, typed_code: str) -> str:
    """/status CODE: that report. /status: this chat's latest reports, newest first."""
    if typed_code:
        report = await report_status.by_code(db, typed_code)
        if report is None:
            return NOT_FOUND
        found = await report_status.standing(db, report)
        return status_line(found.code, found.status, found.merged)
    reports = (
        await db.scalars(
            select(CrisisRequest)
            .join(InboundMessage, InboundMessage.request_id == CrisisRequest.id)
            .where(InboundMessage.channel == Channel.TELEGRAM)
            .where(InboundMessage.sender == chat)
            .order_by(CrisisRequest.created_at.desc(), CrisisRequest.id)
            .limit(STATUS_LIST_LIMIT)
        )
    ).all()
    if not reports:
        return no_reports()
    lines = []
    for report in reports:
        found = await report_status.standing(db, report)
        lines.append(status_line(found.code, found.status, found.merged))
    return "Your latest reports, newest first:\n" + "\n".join(lines)
