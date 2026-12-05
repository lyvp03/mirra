"""Fixtures for tests that need the real Postgres and Redis (docker compose up -d)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.conftest import TEST_DATABASE_URL, TEST_REDIS_URL, build_settings
from tests.integration.accounts import shop  # noqa: F401 - fixture
from tests.integration.orders import checkout  # noqa: F401 - fixture
from tests.integration.products import studio  # noqa: F401 - fixture

from core_api.core.db import create_engine, create_sessionmaker

SERVICE_DIR = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(SERVICE_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return config


@pytest.fixture(scope="session")
def migrated_db() -> None:
    # Migration tests downgrade and upgrade again, but always end at head, so once is enough.
    command.upgrade(alembic_config(), "head")


@pytest.fixture
async def engine(migrated_db: None) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(build_settings())
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_sessionmaker(engine)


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
    suffix = f"{request.node.name}:{uuid.uuid4().hex[:8]}"
    yield f"test:events:{suffix}", f"test:dead:{suffix}"
