"""Fixtures for tests that need the real Postgres (migrated to head) and Redis."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ai_service.core.checkpoint import create_checkpoint_pool
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.uow import SqlAlchemyUnitOfWork
from tests.conftest import TEST_DATABASE_URL, TEST_REDIS_URL, build_settings
from tests.integration.chat_harness import harness  # noqa: F401 - shared fixture
from tests.integration.tryon_fixtures import atelier  # noqa: F401 - shared fixture

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
# Emptied before every test; the other tables are cleared through their foreign keys.
RESET_TABLES = ", ".join(
    f"ai.{name}"
    for name in (
        "search_documents",
        "conversations",
        "ai_cost_records",
        "photo_consents",
        "user_photos",
        "webcam_sessions",
    )
)


def alembic_config() -> Config:
    config = Config(str(AI_SERVICE_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return config


@pytest.fixture(scope="session")
def migrated_db() -> None:
    # Migration tests downgrade and upgrade again, but always end at head, so once is enough.
    command.upgrade(alembic_config(), "head")


@pytest.fixture(scope="module")
def migrated_db_module() -> None:
    """For module-scoped fixtures, which may run before or after the migration tests."""
    command.upgrade(alembic_config(), "head")


@pytest.fixture
async def engine(migrated_db: None) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(build_settings())
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def sessionmaker(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {RESET_TABLES} CASCADE"))
    yield create_sessionmaker(engine)


@pytest.fixture
async def checkpointer(migrated_db: None) -> AsyncIterator[AsyncPostgresSaver]:
    """LangGraph Postgres saver on schema ai (plan D2), as the app builds it."""
    pool = create_checkpoint_pool(TEST_DATABASE_URL)
    await pool.open()
    try:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        yield saver
    finally:
        await pool.close()


@pytest.fixture
def uow_factory(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> Callable[[], SqlAlchemyUnitOfWork]:
    return lambda: SqlAlchemyUnitOfWork(sessionmaker)


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture
def stream_names(request: pytest.FixtureRequest) -> Iterator[tuple[str, str]]:
    """Unique (stream, dead stream) per test, so tests never see each other's messages."""
    import uuid

    suffix = f"{request.node.name}:{uuid.uuid4().hex[:8]}"
    yield f"test:events:{suffix}", f"test:dead:{suffix}"
