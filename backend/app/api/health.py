"""
The one health check: the spaCy model is loaded and the database answers. Served at /health and
/api/v1/health by the same function.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.rate_limit import echo_limit
from app.services import extraction

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    """200 with each dependency's state, or 503 naming what is down."""
    failing = []
    if extraction.nlp is None:
        failing.append("spacy")
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        # A health check must report a failure, not raise it. The cause goes to the log only.
        logger.exception("Health check: database unreachable")
        failing.append("database")

    if failing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unhealthy: " + ", ".join(failing),
        )
    return {"status": "healthy", "dependencies": {"spacy": "loaded", "database": "connected"}}


# Temporary (Phase 5B): shows the caller its own forwarding headers, so the proxy hop count on
# Render can be measured from outside (ADR 0023). Removed in the PR that applies the result.
@router.get("/debug/forwarded", include_in_schema=False, dependencies=[Depends(echo_limit)])
async def forwarded_echo(request: Request) -> dict:
    """The caller's own forwarding data only: no other headers, no cookies."""
    headers = request.headers
    return {
        "x_forwarded_for": [
            p.strip() for p in headers.get("x-forwarded-for", "").split(",") if p.strip()
        ],
        "true_client_ip": headers.get("true-client-ip"),
        "cf_connecting_ip": headers.get("cf-connecting-ip"),
        "x_real_ip": headers.get("x-real-ip"),
        "peer": request.client.host if request.client else None,
    }
