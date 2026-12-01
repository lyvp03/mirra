"""Async SQLAlchemy engine and sessions. The engine is created in the app lifespan, never at import
time, so each event loop (app run, test) gets its own connection pool."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from core_api.core.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    # hide_parameters: database errors reach the logs without e-mails or hashes.
    return create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
