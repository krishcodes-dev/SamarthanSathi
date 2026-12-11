"""
Prove that both database drivers verify TLS the way production connects (ADR 0029), without
touching Neon. CI runs it in the API image and on the GitHub runner that runs the nightly reset.

    python -m scripts.check_db_tls <url-of-a-postgres-with-a-self-signed-certificate>

The URL asks for TLS the way Neon's does (sslmode=require). Checks:
1. control: plain libpq with sslmode=require connects (the server does speak TLS);
2. the app's libpq URL (Alembic, the reset's migration) refuses the self-signed certificate;
3. the app's asyncpg engine refuses it too;
4. the CA bundle both use verifies a real public certificate chain (so the refusals above are
   verification at work, not a broken trust store).
Exits 1 if any check fails.

    SSL_CERT_FILE=<that server's certificate> python -m scripts.check_db_tls <url> --expect-trusted

checks the other half: with the certificate trusted, both drivers connect under verify-full.
"""

import asyncio
import logging
import socket
import ssl
import sys

import psycopg2
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import asyncpg_engine_args, ca_bundle, to_asyncpg_url, to_psycopg2_url

logger = logging.getLogger("check_db_tls")

PUBLIC_TLS_HOST = "github.com"  # reachable from every CI job; any public HTTPS host would do
TIMEOUT_SECONDS = 10


def libpq_dsn(url: str) -> str:
    """psycopg2.connect() wants a plain postgresql:// URL, without SQLAlchemy's driver suffix."""
    return url.replace("postgresql+psycopg2://", "postgresql://", 1)


def refused(error: Exception) -> bool:
    message = str(error).lower()
    return "certificate verify failed" in message or "self-signed" in message


async def asyncpg_connects(url: str) -> None:
    engine_url, connect_args = asyncpg_engine_args(to_asyncpg_url(url))
    engine = create_async_engine(engine_url, connect_args=connect_args)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


def main(url: str) -> int:
    failures = []
    logger.info("CA bundle: %s; libpq %s", ca_bundle(), psycopg2.__libpq_version__)

    plain = libpq_dsn(to_psycopg2_url(url).split("?")[0]) + "?sslmode=require"
    psycopg2.connect(plain, connect_timeout=TIMEOUT_SECONDS).close()
    logger.info("1. control: sslmode=require without verification connects")

    app_libpq = libpq_dsn(to_psycopg2_url(to_asyncpg_url(url)))
    try:
        psycopg2.connect(app_libpq, connect_timeout=TIMEOUT_SECONDS).close()
        failures.append("2. libpq connected to a self-signed server")
    except psycopg2.OperationalError as error:
        if not refused(error):
            failures.append(f"2. libpq failed, but not on the certificate: {error}")
        else:
            logger.info("2. libpq (verify-full, the CA bundle) refuses the self-signed certificate")

    try:
        asyncio.run(asyncpg_connects(url))
        failures.append("3. asyncpg connected to a self-signed server")
    except Exception as error:  # the driver's own error type, wrapped or not
        if not refused(error):
            failures.append(f"3. asyncpg failed, but not on the certificate: {error!r}")
        else:
            logger.info("3. asyncpg (verifying context, the CA bundle) refuses the certificate")

    context = ssl.create_default_context(cafile=ca_bundle())
    with socket.create_connection((PUBLIC_TLS_HOST, 443), timeout=TIMEOUT_SECONDS) as sock:
        with context.wrap_socket(sock, server_hostname=PUBLIC_TLS_HOST):
            logger.info("4. the CA bundle verifies %s's real certificate", PUBLIC_TLS_HOST)

    for failure in failures:
        logger.error("FAILED %s", failure)
    return 1 if failures else 0


def main_trusted(url: str) -> int:
    """With SSL_CERT_FILE set to the server's own certificate (so it is a trusted CA): both
    drivers connect under full verification, host name included. The positive half of the proof."""
    logger.info("CA bundle: %s", ca_bundle())
    psycopg2.connect(
        libpq_dsn(to_psycopg2_url(to_asyncpg_url(url))), connect_timeout=TIMEOUT_SECONDS
    ).close()
    logger.info("5. libpq connects with verify-full when the certificate is trusted")
    asyncio.run(asyncpg_connects(url))
    logger.info("6. asyncpg connects with its verifying context when the certificate is trusted")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    trusted = "--expect-trusted" in sys.argv[2:]
    sys.exit(main_trusted(sys.argv[1]) if trusted else main(sys.argv[1]))
