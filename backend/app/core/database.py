"""
Database configuration and session management.
Uses SQLAlchemy 2.0 async engine with PostgreSQL (asyncpg).

The engine and session factory are created on first use, so importing models doesn't require a
database URL. The schema is managed by Alembic migrations, not created at startup.
"""

from collections.abc import AsyncGenerator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import asyncpg_engine_args, get_settings


# SQLAlchemy 2.0 declarative base
class Base(DeclarativeBase):
    """Base class for all database models."""

    pass


@lru_cache
def get_engine() -> AsyncEngine:
    """Create the async engine once per process."""
    settings = get_settings()
    # A URL asking for TLS gets verify-full (ADR 0029): the certificate and the host are checked.
    url, connect_args = asyncpg_engine_args(settings.DATABASE_URL)
    return create_async_engine(
        url,
        connect_args=connect_args,
        echo=settings.DEBUG,  # Log SQL queries in debug mode
        pool_pre_ping=True,  # Verify connections before using them
        # A database error's message leaves out the statement's values: they hold message text,
        # phone numbers, senders and emails, and the error is logged (docs/privacy.md).
        hide_parameters=True,
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Session factory bound to the shared engine."""
    return async_sessionmaker(
        get_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency for FastAPI routes to get database session.

    Usage:
        @app.get("/items")
        async def read_items(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with get_sessionmaker()() as session:
        try:
            yield session
            # Routes commit explicitly; nothing is auto-committed here.
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
