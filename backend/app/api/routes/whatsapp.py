"""WhatsApp's webhook (gameplan 8.4, ADR 0034): Meta's verification (GET) and its updates (POST),
signed with the app secret. Both answer 404 while the channel isn't configured."""

import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.rate_limit import whatsapp_verify_limit
from app.services.whatsapp import WEBHOOK_PATH, handle_payload, signature_ok, verify_ok

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Channels"])


def enabled() -> Settings:
    settings = get_settings()
    if not settings.whatsapp_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return settings


@router.get(
    WEBHOOK_PATH,
    summary="Meta's webhook verification for WhatsApp",
    description=(
        "Meta only: hub.mode=subscribe with the right hub.verify_token gets hub.challenge back "
        "as plain text; anything else 403. 404 while the channel isn't configured. Limited per IP."
    ),
    response_class=PlainTextResponse,
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "Not subscribe, or a wrong verify token"},
        status.HTTP_404_NOT_FOUND: {"description": "The WhatsApp channel isn't configured"},
    },
    dependencies=[Depends(public), Depends(whatsapp_verify_limit)],
)
async def whatsapp_verify(
    mode: str | None = Query(None, alias="hub.mode"),
    token: str | None = Query(None, alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
    settings: Settings = Depends(enabled),
) -> PlainTextResponse:
    if settings.WHATSAPP_VERIFY_TOKEN is None or not verify_ok(
        mode, token, settings.WHATSAPP_VERIFY_TOKEN
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return PlainTextResponse(challenge)


@router.post(
    WEBHOOK_PATH,
    summary="WhatsApp's updates for the test number",
    description=(
        "Meta only: checks X-Hub-Signature-256 on the raw body (401 without a valid one, nothing "
        "stored). 404 while the channel isn't configured. Every message in the POST is stored "
        "before the 200; an error only when the API failed, so Meta retries then. Limited per "
        "sender, not per IP."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or wrong signature"},
        status.HTTP_404_NOT_FOUND: {"description": "The WhatsApp channel isn't configured"},
    },
    dependencies=[Depends(public)],
)
async def whatsapp_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    signature: str | None = Header(None, alias="X-Hub-Signature-256"),
    settings: Settings = Depends(enabled),
) -> dict[str, bool]:
    body = await request.body()
    secret = settings.WHATSAPP_APP_SECRET
    # Before parsing: the HMAC is over these exact bytes.
    if secret is None or not signature_ok(body, signature, secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    try:
        payload = json.loads(body)
    except ValueError:
        logger.warning("WhatsApp webhook: a signed body that isn't JSON, ignored")
        return {"ok": True}
    # Inline (gameplan v1.23): every message is stored, and its reply is an outbox row, before
    # the 200. The replies are sent after the commits, so this doesn't wait for the Graph API.
    outcomes = await handle_payload(db, payload, settings.WHATSAPP_PHONE_NUMBER_ID or "")
    logger.info("WhatsApp update: %s", ", ".join(outcomes) or "nothing to handle")
    return {"ok": True}
