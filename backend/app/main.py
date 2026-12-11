"""
FastAPI application entry point.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import api_router
from app.api.health import router as health_router
from app.api.policies import public
from app.core.config import get_settings
from app.core.database import get_engine
from app.services.auth import shutdown_hash_pool
from app.services.extraction import nlp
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

    yield

    logger.info("Shutting down")
    shutdown_hash_pool()
    await get_engine().dispose()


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

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Any unexpected error: the traceback goes to the log, the client gets a generic 500."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# One health check, at /health only: the platform's probe and the dashboard both call it there.
app.include_router(health_router, tags=["Health"])
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/", dependencies=[Depends(public)])
async def root() -> dict[str, str]:
    """Root endpoint."""
    return {"message": f"Welcome to {settings.APP_NAME} API", "docs": "/docs", "health": "/health"}
