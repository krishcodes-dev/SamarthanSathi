"""The Telegram bot's webhook (gameplan 8.3, ADR 0033). Telegram posts every update here with the
secret it was registered with; anything without it is refused before the body is read."""

import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public
from app.core.config import get_settings
from app.core.database import get_db
from app.services.telegram import WEBHOOK_PATH, handle_update

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Channels"])


@router.post(
    WEBHOOK_PATH,
    summary="Telegram's updates for @samarthansathi_bot",
    description=(
        "Telegram only: checks X-Telegram-Bot-Api-Secret-Token (401 without it). 404 while the "
        "channel isn't configured. 200 for every update handled or ignored; an error only when "
        "the API failed, so Telegram retries then. Limited per chat, not per IP."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or wrong secret token"},
        status.HTTP_404_NOT_FOUND: {"description": "The Telegram channel isn't configured"},
    },
    dependencies=[Depends(public)],
)
async def telegram_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    secret_token: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, bool]:
    settings = get_settings()
    secret = settings.TELEGRAM_WEBHOOK_SECRET
    if not settings.telegram_enabled or secret is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    # Constant time: a wrong guess takes as long however many characters it got right.
    if secret_token is None or not hmac.compare_digest(secret_token.encode(), secret.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    try:
        update = await request.json()
    except ValueError:
        logger.warning("Telegram webhook: a body that isn't JSON, ignored")
        return {"ok": True}
    # Handled inline (intake, then the outbox row); the reply is sent after the commit, so this
    # answers without waiting for Telegram's sendMessage.
    outcome = await handle_update(db, update)
    logger.info("Telegram update: %s", outcome)
    return {"ok": True}
