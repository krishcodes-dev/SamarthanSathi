"""
Reset the public demo database (gameplan 5.3): migrate, empty every table the app writes, and seed
the 33 demo resources and the two demo accounts again, then six sample reports through the normal
intake (ADR 0039), so the queue isn't empty. Run nightly by .github/workflows/demo-reset.yml.

    DEMO_RESET_CONFIRM=yes DATABASE_URL=<demo url> python reset_demo.py

With DEMO_RESET_SKIP_WITHIN_HOURS=N (the workflow sets it for scheduled runs only), it changes
nothing and exits 0 when a complete reset (all six sample reports) finished in the last N hours.

It deletes every request, inbound and outbound message, dispatch, audit event, feedback row,
correction, resource, provider, user and refresh token in the database DATABASE_URL names, so it
refuses to start unless DEMO_RESET_CONFIRM=yes, and it logs the host and database it is about to
reset (never the password) before touching anything.
"""

import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker
from app.models.crisis import Channel, InboundMessage, RequestStatus
from app.services.intake import InboundText, MessageConflict, intake
from app.services.pipeline import InvalidMessage
from seed_resources import DEMO_ACCOUNTS, RESOURCES, seed_statements

logger = logging.getLogger("reset_demo")
# Its own level: alembic.ini sets the root logger to WARN during the migration step.
logger.setLevel(logging.INFO)

CONFIRM_VAR = "DEMO_RESET_CONFIRM"
# Hours: skip when a complete reset is that recent. Set by the workflow on schedule events only, as
# GitHub runs them hours late (ADR 0039); unset or empty, as by hand, the reset always runs.
SKIP_WITHIN_VAR = "DEMO_RESET_SKIP_WITHIN_HOURS"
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


# The sample reports each reset leaves in the queue (ADR 0039): invented texts (no real person,
# organisation or phone number), U1 to U4, five different needs (each one the seed stocks, so each
# can be dispatched), each place in the local gazetteer
# so no text goes to the geocoder. Never dispatched: the queue starts with them open.
SAMPLE_REPORTS = (
    "URGENT: elderly man unconscious and not breathing near Dadar Station, "
    "need an ambulance immediately",
    "Family of 6 trapped on the first floor in Kurla West, flood water rising fast, "
    "need rescue boat",
    "Pregnant woman in labour at Malad West, need transport to hospital quickly",
    "Need drinking water for 40 people at a relief camp in Dharavi, supply ran out this morning",
    "Need 50 food packets for 25 families in Ghatkopar East, nothing to eat since yesterday",
    "Need shelter for 12 people in Powai for the night, not urgent",
)
# The web form's client_message_id for each sample: fixed, so intake's idempotency makes a second
# run on the same night a no-op.
SAMPLE_ID_PREFIX = "demo-sample-"
# The statuses a sample may have and still count: open, as a visitor should find it.
OPEN_STATUSES = (RequestStatus.NEW, RequestStatus.IN_PROGRESS)
# Exit code when fewer samples than SAMPLE_REPORTS became open requests: the run fails, visibly.
SAMPLES_SHORT_EXIT = 1


async def seed_sample_reports(session: AsyncSession) -> list[str]:
    """The sample reports, through intake: the same pipeline, rules and scoring as the web form.
    Intake commits per report, so this runs after the reset's own commit. Returns the reference
    codes of the samples that became open requests; one intake refuses is logged and left out."""
    codes: list[str] = []
    for number, report in enumerate(SAMPLE_REPORTS, start=1):
        try:
            request, _ = await intake(
                session,
                InboundText(
                    channel=Channel.WEB,
                    external_id=f"{SAMPLE_ID_PREFIX}{number}",
                    sender=None,
                    text=report,
                ),
            )
        except (InvalidMessage, MessageConflict) as e:
            logger.error("Sample report %d was refused: %s", number, type(e).__name__)
            continue
        if request.status in OPEN_STATUSES:
            codes.append(request.reference_code)
    return codes


async def last_complete_reset(session: AsyncSession, window: timedelta) -> datetime | None:
    """When the last complete reset finished, if every sample report from it was received within
    `window` (the database's clock); None if any is missing or older, so the reset runs again."""
    ids = [f"{SAMPLE_ID_PREFIX}{n}" for n in range(1, len(SAMPLE_REPORTS) + 1)]
    received, finished = (
        await session.execute(
            select(
                func.count(func.distinct(InboundMessage.external_id)),
                func.max(InboundMessage.received_at),
            ).where(
                InboundMessage.channel == Channel.WEB,
                InboundMessage.external_id.in_(ids),
                InboundMessage.received_at >= func.now() - window,
            )
        )
    ).one()
    return finished if received == len(ids) else None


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


async def reset_database(skip_within: timedelta | None = None) -> list[str] | None:
    """Reset, then the sample reports; their reference codes, as seed_sample_reports gives them.
    With skip_within, None (and nothing changed) when a complete reset is that recent."""
    try:
        async with get_sessionmaker()() as session:
            if skip_within is not None:
                finished = await last_complete_reset(session, skip_within)
                if finished is not None:
                    logger.info(
                        "Skipped (a scheduled run): the last complete reset finished at %s, "
                        "within the last %g hours; a manual run always resets",
                        finished.astimezone().isoformat(timespec="seconds"),
                        skip_within / timedelta(hours=1),
                    )
                    return None
            await reset(session)
            await session.commit()
            return await seed_sample_reports(session)
    finally:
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
    hours = os.environ.get(SKIP_WITHIN_VAR)
    codes = asyncio.run(reset_database(timedelta(hours=float(hours)) if hours else None))
    if codes is None:
        return 0
    logger.info(
        "Done: requests, inbound and outbound messages, dispatches, audit events, feedback, "
        "corrections and sessions deleted; %d resources, %d demo accounts and %d sample reports "
        "seeded",
        len(RESOURCES),
        len(DEMO_ACCOUNTS),
        len(codes),
    )
    # Sample data, invented: the codes are safe to print, and let anyone check the status page.
    logger.info("Sample report codes: %s", ", ".join(codes))
    if len(codes) < len(SAMPLE_REPORTS):
        logger.error(
            "Only %d of %d sample reports became open requests", len(codes), len(SAMPLE_REPORTS)
        )
        return SAMPLES_SHORT_EXIT
    return 0


if __name__ == "__main__":
    sys.exit(main())
