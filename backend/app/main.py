"""
FastAPI application entry point.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import api_router
from app.api.health import router as health_router
from app.api.policies import public
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import Settings, get_settings
from app.core.database import get_engine, get_sessionmaker
from app.core.security_headers import SECURITY_HEADERS, SecurityHeadersMiddleware
from app.models.crisis import Channel
from app.services.auth import shutdown_hash_pool
from app.services.extraction import nlp
from app.services.outbox import Transport, sender
from app.services.telegram import (
    SEND_TIMEOUT_SECONDS,
    TelegramTransport,
    register_webhook,
    webhook_url,
)
from app.services.whatsapp import WhatsAppTransport
from app.utils.logger import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Fail fast at startup if spaCy or the database is missing; dispose the engine on shutdown."""
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.ENV)

    if nlp is None:
        raise RuntimeError(
            "spaCy model 'en_core_web_md' not loaded. "
            "Run: pip install -r requirements.txt (it installs the model from a pinned wheel)"
        )

    # The schema is managed by Alembic (`make db-migrate`); nothing is created here.
    try:
        async with get_engine().begin() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        raise RuntimeError(f"Database connection failed: {e}") from e
    logger.info("spaCy model loaded and database reachable")

    # The outbox's channels (ADR 0032): each only when its settings are all set.
    http = httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS)
    transports: dict[Channel, Transport] = {}
    telegram = None
    if settings.telegram_enabled and settings.TELEGRAM_BOT_TOKEN:
        telegram = TelegramTransport(settings.TELEGRAM_BOT_TOKEN, settings.TELEGRAM_API_BASE, http)
        transports[Channel.TELEGRAM] = telegram
    if settings.whatsapp_enabled:
        transports[Channel.WHATSAPP] = WhatsAppTransport(
            settings.WHATSAPP_ACCESS_TOKEN or "",
            settings.WHATSAPP_PHONE_NUMBER_ID or "",
            settings.WHATSAPP_API_BASE,
            http,
        )
    sender.start(get_sessionmaker(), transports)
    # In the background: neither the boot nor the health check waits for Telegram or the sweep.
    startup = asyncio.create_task(startup_jobs(settings, telegram))

    yield

    logger.info("Shutting down")
    startup.cancel()
    sender.stop()  # anything still pending is sent by the next startup's sweep
    await http.aclose()
    shutdown_hash_pool()
    await get_engine().dispose()


async def startup_jobs(settings: Settings, telegram: TelegramTransport | None) -> None:
    """Register the Telegram webhook, then send what the outbox still holds. Each failure is
    logged (by type: a Bot API error could carry its URL, and so the token) and stops nothing."""
    if telegram is not None and settings.TELEGRAM_WEBHOOK_SECRET:
        if settings.PUBLIC_API_URL:
            url = webhook_url(settings.PUBLIC_API_URL, settings.API_V1_PREFIX)
            await register_webhook(telegram, url, settings.TELEGRAM_WEBHOOK_SECRET)
        else:
            logger.warning("Telegram webhook not registered: PUBLIC_API_URL isn't set")
    try:
        await sender.sweep()
    except Exception as error:
        logger.error("Outbox: startup sweep failed (%s)", type(error).__name__)


# What the dashboard sends across origins: reads, writes and edits; the token and JSON bodies.
CORS_METHODS = ["GET", "POST", "PATCH"]
CORS_HEADERS = ["Authorization", "Content-Type"]


# The ASGI entrypoint is the one module that reads settings at import: uvicorn needs a built app.
settings = get_settings()
configure_logging()

# No `debug=`: in debug mode Starlette answers a crash with the traceback, even when a handler is
# registered. DEBUG only turns on SQL echo (app/core/database.py).
app = FastAPI(
    title=settings.APP_NAME,
    description="Crisis Need to Resource Matching Engine",
    version="0.1.0",
    lifespan=lifespan,
)

# Innermost: a body over the limit is refused with CORS and the security headers on the 413.
app.add_middleware(BodyLimitMiddleware, api_prefix=settings.API_V1_PREFIX)
# Only the dashboard's origin (CORS_ORIGINS; production sets the deployed one), with cookies for the
# refresh route, and only the methods and headers the dashboard sends.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=CORS_METHODS,
    allow_headers=CORS_HEADERS,
)
# Added last, so it is the outermost: CORS answers and preflights get the headers too.
app.add_middleware(SecurityHeadersMiddleware)


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Any unexpected error: the traceback goes to the log, the client gets a generic 500."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
        # Sent from outside every middleware, so the security headers are added here.
        headers=SECURITY_HEADERS,
    )


# One health check, at /health only: the platform's probe and the dashboard both call it there.
app.include_router(health_router, tags=["Health"])
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/", dependencies=[Depends(public)])
async def root() -> dict[str, str]:
    """Root endpoint."""
    return {"message": f"Welcome to {settings.APP_NAME} API", "docs": "/docs", "health": "/health"}
