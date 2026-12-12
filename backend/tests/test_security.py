"""The security audit's fixes (gameplan 9.5, Phase 9A): each test fails without its fix."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import get_engine

PHONE = "9876543210"


async def test_a_database_error_never_carries_the_statements_values():
    """An error is logged with its message (main.py's 500 handler): the values must not be in it.
    The failure the audit found: a NUL in a message, which Postgres refuses."""
    engine = get_engine()
    try:
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError) as error:
                await conn.execute(text("SELECT CAST(:v AS text)"), {"v": f"call {PHONE} \x00"})
    finally:
        await engine.dispose()
        get_engine.cache_clear()
    assert PHONE not in str(error.value)
    assert "hidden due to hide_parameters" in str(error.value)
