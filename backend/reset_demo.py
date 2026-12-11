"""
Reset the public demo database (gameplan 5.3): migrate, empty every table the app writes, and seed
the 33 demo resources and the two demo accounts again. Run nightly by
.github/workflows/demo-reset.yml.

    DEMO_RESET_CONFIRM=yes DATABASE_URL=<demo url> python reset_demo.py

It deletes every request, inbound and outbound message, dispatch, audit event, feedback row,
correction, resource, provider, user and refresh token in the database DATABASE_URL names, so it
refuses to start unless DEMO_RESET_CONFIRM=yes, and it logs the host and database it is about to
reset (never the password) before touching anything.
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker
from seed_resources import DEMO_ACCOUNTS, RESOURCES, seed_statements

logger = logging.getLogger("reset_demo")
# Its own level: alembic.ini sets the root logger to WARN during the migration step.
logger.setLevel(logging.INFO)

CONFIRM_VAR = "DEMO_RESET_CONFIRM"
BACKEND_DIR = Path(__file__).resolve().parent
# Every table the app writes. Resources are emptied too, so the demo ends with exactly the seeded
# 33 at their seeded stock; users too, so only the demo accounts remain, and emptying
# refresh_tokens ends every session. alembic_version is kept.
TABLES = (
    "refresh_tokens",
    "users",
    "audit_events",
    "dispatch_logs",
    "feedback_user",
    "feedback_dispatcher",
    "reporter_corrections",
    "outbound_messages",
    "inbound_messages",
    "crisis_requests",
    "resources",
    "providers",
)


def describe_target(url: str) -> str:
    """Where a reset would go, safe to print: host, port and database, no user or password."""
    parsed = make_url(url)
    return f"host={parsed.host} port={parsed.port or 5432} database={parsed.database}"


def confirmed(environ: dict[str, str]) -> bool:
    return environ.get(CONFIRM_VAR) == "yes"


async def reset(session: AsyncSession) -> None:
    """Empty the tables and seed again, in the caller's transaction (all or nothing)."""
    await session.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    for statement in seed_statements():
        await session.execute(statement)


async def reset_database() -> None:
    async with get_sessionmaker()() as session:
        await reset(session)
        await session.commit()
    await get_engine().dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    if not confirmed(dict(os.environ)):
        logger.error("Refusing to reset: set %s=yes to confirm.", CONFIRM_VAR)
        return 2
    logger.info("Resetting the demo database at %s", describe_target(get_settings().DATABASE_URL))

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")
    asyncio.run(reset_database())
    logger.info(
        "Done: requests, inbound and outbound messages, dispatches, audit events, feedback, "
        "corrections and sessions deleted; %d resources and %d demo accounts seeded",
        len(RESOURCES),
        len(DEMO_ACCOUNTS),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
