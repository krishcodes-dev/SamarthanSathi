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

from app.core.config import get_settings


# SQLAlchemy 2.0 declarative base
class Base(DeclarativeBase):
    """Base class for all database models."""

    pass


@lru_cache
def get_engine() -> AsyncEngine:
    """Create the async engine once per process."""
    settings = get_settings()
    return create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,  # Log SQL queries in debug mode
        pool_pre_ping=True,  # Verify connections before using them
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
            # Only commit if no exception occurred
            # If the route raised an exception, the session should be rolled back by the route or here
            # But auto-commit in finally was dangerous
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """
    Initialize database tables.
    To be called on application startup.
    """
    async with get_engine().begin() as conn:
        # Import all models here so they are registered with Base.metadata
        import app.models  # noqa: F401

        await conn.run_sync(Base.metadata.create_all)
