"""
The one health check: the spaCy model is loaded and the database answers. Served at /health and
/api/v1/health by the same function.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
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
