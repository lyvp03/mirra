"""CF-08: Alembic on a real Postgres, as the limited role mirra_core."""

from __future__ import annotations

import asyncio

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import create_async_engine
from tests.conftest import TEST_DATABASE_URL
from tests.integration.conftest import alembic_config

pytestmark = pytest.mark.integration


def query(sql: str) -> list:
    async def run() -> list:
        engine = create_async_engine(TEST_DATABASE_URL, poolclass=pool.NullPool)
        try:
            async with engine.connect() as connection:
                return list((await connection.execute(text(sql))).all())
        finally:
            await engine.dispose()

    return asyncio.run(run())


def versions() -> list[str]:
    return [row[0] for row in query("SELECT version_num FROM core.alembic_version")]


def test_cf08_upgrade_downgrade_upgrade() -> None:
    config = alembic_config()
    head = ScriptDirectory.from_config(config).get_current_head()

    command.upgrade(config, "head")
    assert versions() == [head]

    command.downgrade(config, "base")
    assert versions() == []

    command.upgrade(config, "head")
    assert versions() == [head]


def test_cf08_migrations_run_as_a_limited_role() -> None:
    # B3 5-2: one database user per schema.
    [(user, is_superuser)] = query(
        "SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user"
    )
    assert (user, is_superuser) == ("mirra_core", False)


def test_cf08_core_can_use_no_other_service_schema() -> None:
    usable = query(
        "SELECT nspname FROM pg_namespace "
        "WHERE has_schema_privilege(nspname, 'USAGE') "
        "AND nspname NOT IN ('core', 'public', 'pg_catalog', 'information_schema') "
        "AND nspname NOT LIKE 'pg\\_%'"
    )
    assert usable == []
