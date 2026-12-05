"""C10 D2: `core-worker set-setting KEY VALUE` changes a setting as the Admin's editor would:
checked by the registry, one history row by the system, `settings.updated` after the commit;
the value it already has writes nothing."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from tests.conftest import TEST_DATABASE_URL, TEST_REDIS_URL, build_settings

from core_api.domain.events import SETTINGS_STREAM
from core_api.workers.app import main, set_setting

pytestmark = pytest.mark.integration

KEY = "tryon.terms_version"


class Store:
    def __init__(self, sessionmaker, redis) -> None:
        self.sessionmaker, self.redis = sessionmaker, redis

    async def sql(self, statement: str, **values) -> list[tuple]:
        async with self.sessionmaker() as session:
            result = await session.execute(text(statement), values)
            rows = result.fetchall() if result.returns_rows else []
            await session.commit()
        return [tuple(row) for row in rows]

    async def value(self, key: str = KEY):
        rows = await self.sql("SELECT value FROM core.settings WHERE key = :key", key=key)
        return rows[0][0] if rows else "missing"

    async def history(self, key: str = KEY) -> list[tuple]:
        """(value, actor) oldest first."""
        return await self.sql(
            "SELECT new_value, actor_id FROM core.setting_history WHERE setting_key = :key "
            "ORDER BY created_at, id",
            key=key,
        )

    async def events(self) -> list[tuple[str, str]]:
        entries = await self.redis.xrange(SETTINGS_STREAM)
        return [(f["type"], json.loads(f["data"])["key"]) for _, f in entries]


@pytest.fixture
async def store(sessionmaker, redis) -> AsyncIterator[Store]:
    store = Store(sessionmaker, redis)
    empty = "TRUNCATE core.settings, core.setting_history CASCADE"
    await store.sql(empty)
    await store.sql(  # as the seed left it before C10
        "INSERT INTO core.settings (key, value) VALUES (:key, '\"2026-11\"')", key=KEY
    )
    await store.sql(
        "INSERT INTO core.setting_history (setting_key, new_value) VALUES (:key, '\"2026-11\"')",
        key=KEY,
    )
    await redis.delete(SETTINGS_STREAM)
    yield store
    await store.sql(empty)
    await redis.delete(SETTINGS_STREAM)


async def test_c10_set_setting_writes_history_and_announces(store: Store, caplog) -> None:
    caplog.set_level(logging.INFO, logger="core_api.workers.app")

    await set_setting(build_settings(), KEY, "2026-12")

    assert await store.value() == "2026-12"
    assert await store.history() == [("2026-11", None), ("2026-12", None)]  # None: the system
    assert await store.events() == [("settings.updated", KEY)]
    assert 'tryon.terms_version = "2026-12"' in caplog.text


async def test_c10_setting_the_current_value_writes_nothing(store: Store, caplog) -> None:
    await set_setting(build_settings(), KEY, "2026-12")
    caplog.set_level(logging.INFO, logger="core_api.workers.app")

    await set_setting(build_settings(), KEY, "2026-12")

    assert len(await store.history()) == 2
    assert await store.events() == [("settings.updated", KEY)]
    assert 'already "2026-12": nothing written' in caplog.text


async def test_c10_values_are_read_as_json(store: Store) -> None:
    await set_setting(build_settings(), "tryon.daily_image_quota", "7")
    await set_setting(build_settings(), "shipping.warehouse_location", '{"lat": 21, "lng": 105.8}')

    assert await store.value("tryon.daily_image_quota") == 7
    assert await store.value("shipping.warehouse_location") == {"lat": 21, "lng": 105.8}


async def test_c10_a_setting_without_a_row_gets_one(store: Store) -> None:
    await store.sql("TRUNCATE core.settings, core.setting_history CASCADE")

    await set_setting(build_settings(), KEY, "2026-12")

    assert await store.value() == "2026-12"
    assert await store.history() == [("2026-12", None)]


@pytest.fixture
def worker_env(monkeypatch) -> None:
    """main() reads its settings from the environment: point it at the test services."""
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", TEST_REDIS_URL)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")


@pytest.mark.parametrize(
    ("argv", "reason"),
    [
        (["set-setting", "tryon.nope", "1"], "No setting tryon.nope"),
        (["set-setting", KEY, "x" * 21], "tryon.terms_version: String should have at most 20"),
        (["set-setting", "tryon.daily_image_quota", "true"], "tryon.daily_image_quota:"),
        (["set-setting", KEY], "set-setting needs KEY VALUE"),
        (["set-setting", KEY, "2026-12", "extra"], "set-setting needs KEY VALUE"),
    ],
)
def test_c10_refusals_exit_with_2_and_say_why(worker_env, caplog, argv, reason) -> None:
    caplog.set_level(logging.ERROR, logger="core_api.workers.app")

    assert main(argv) == 2
    assert reason in caplog.text
