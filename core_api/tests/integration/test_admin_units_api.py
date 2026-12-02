"""PAC-03: seeding provinces and wards from the CSV, and the public lists (plan C4 2, 4)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import text
from tests.conftest import build_settings
from tests.integration.test_seed import Announcements, MemoryStorage
from tests.unit.test_admin_units import TEST_ADMIN_UNITS

from core_api.adapters.admin_units_csv import DEFAULT_ADMIN_UNITS, read_admin_units
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.admin_units import AdminUnits, WardRecord, resolve
from core_api.main import create_app
from core_api.services.seed import AdminUnitReport, SeedService
from core_api.workers.app import load_admin_units

pytestmark = pytest.mark.integration

API = "/api/v1"
CLEAN = "TRUNCATE core.provinces, core.wards CASCADE"


def shipped_units() -> AdminUnits:
    """The test file: codes no real unit uses."""
    return resolve(read_admin_units(TEST_ADMIN_UNITS))


async def sql(sessionmaker, statement: str) -> list[tuple]:
    async with sessionmaker() as session:
        result = await session.execute(text(statement))
        rows = [tuple(r) for r in result.fetchall()] if result.returns_rows else []
        await session.commit()
    return rows


@pytest.fixture
async def seeder(sessionmaker) -> AsyncIterator[SeedService]:
    await sql(sessionmaker, CLEAN)
    yield SeedService(lambda: SqlAlchemyUnitOfWork(sessionmaker), MemoryStorage(), Announcements())
    await sql(sessionmaker, CLEAN)


@pytest.fixture
async def client(seeder) -> AsyncIterator[httpx.AsyncClient]:
    await seeder.seed_admin_units(shipped_units())
    app = create_app(build_settings())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


# --------------------------------------------------------------------------- seed


async def test_pac03_seeding_twice_adds_once(seeder, sessionmaker) -> None:
    first = await seeder.seed_admin_units(shipped_units())
    second = await seeder.seed_admin_units(shipped_units())

    assert first == AdminUnitReport(provinces_added=2, wards_added=7, updated=0)
    assert second == AdminUnitReport(provinces_added=0, wards_added=0, updated=0)
    assert await sql(sessionmaker, "SELECT count(*) FROM core.wards") == [(7,)]


async def test_pac03_a_ward_without_coordinates_is_stored_at_its_province_centre(
    seeder, sessionmaker
) -> None:
    await seeder.seed_admin_units(shipped_units())

    rows = await sql(sessionmaker, "SELECT lat, lng FROM core.wards WHERE code = '99004'")

    assert rows == [(21.0285, 105.8542)]


async def test_pac03_a_new_file_updates_by_code_and_never_deletes(seeder, sessionmaker) -> None:
    await seeder.seed_admin_units(shipped_units())
    units = shipped_units()
    renamed = replace(units.wards[0], name="Phường Mới")
    smaller = AdminUnits(units.provinces[:1], [renamed])

    report = await seeder.seed_admin_units(smaller)

    assert report == AdminUnitReport(provinces_added=0, wards_added=0, updated=1)
    names = await sql(sessionmaker, f"SELECT name FROM core.wards WHERE code = '{renamed.code}'")
    assert names == [("Phường Mới",)]
    assert await sql(sessionmaker, "SELECT count(*) FROM core.wards") == [(7,)]
    assert await sql(sessionmaker, "SELECT count(*) FROM core.provinces") == [(2,)]


async def test_pac03_a_ward_of_an_unknown_province_stops_the_whole_seed(
    seeder, sessionmaker
) -> None:
    stray = WardRecord("97001", "97", "Phường Lạc", 1.0, 1.0)
    units = shipped_units()

    with pytest.raises(ValueError, match="97"):
        await seeder.seed_admin_units(AdminUnits(units.provinces, [*units.wards, stray]))

    assert await sql(sessionmaker, "SELECT count(*) FROM core.wards") == [(0,)]


# --------------------------------------------------------------------------- API


async def test_pac03_provinces_by_name_without_coordinates_cached_for_a_day(client) -> None:
    response = await client.get(f"{API}/provinces")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "public, max-age=86400"
    assert response.json() == {
        "items": [
            {"code": "98", "name": "Thành phố Mẫu (dữ liệu thử)"},
            {"code": "99", "name": "Tỉnh Thử Nghiệm (dữ liệu thử)"},
        ]
    }


async def test_pac03_wards_of_a_province_by_name(client) -> None:
    response = await client.get(f"{API}/provinces/98/wards")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "public, max-age=86400"
    assert response.json()["items"] == [
        {"code": "98001", "name": "Phường Bến Mẫu (dữ liệu thử)"},
        {"code": "98002", "name": "Phường Chợ Mẫu (dữ liệu thử)"},
        {"code": "98003", "name": "Xã Đồng Mẫu (dữ liệu thử)"},
    ]


@pytest.mark.parametrize("code", ["97", "x" * 6])
async def test_pac03_an_unknown_province_is_not_found(client, code: str) -> None:
    response = await client.get(f"{API}/provinces/{code}/wards")

    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert "max-age" not in response.headers.get("cache-control", "")


async def test_pac03_the_seed_command_loads_the_shipped_file(seeder, sessionmaker) -> None:
    await load_admin_units(build_settings(), DEFAULT_ADMIN_UNITS)
    await load_admin_units(build_settings(), DEFAULT_ADMIN_UNITS)  # again: nothing changes

    assert await sql(sessionmaker, "SELECT count(*) FROM core.provinces") == [(34,)]
    assert await sql(sessionmaker, "SELECT count(*) FROM core.wards") == [(3321,)]
    # The warehouse's ward (B1 6.3); another "Phường Hoàng Mai" lies in Nghệ An.
    found = await sql(
        sessionmaker,
        "SELECT p.name FROM core.wards w JOIN core.provinces p ON p.code = w.province_code "
        "WHERE w.name = 'Phường Hoàng Mai' ORDER BY p.code",
    )
    assert found == [("Thành phố Hà Nội",), ("Tỉnh Nghệ An",)]


async def test_pac03_a_bad_file_stops_the_seed_command_before_the_database(
    seeder, sessionmaker, tmp_path
) -> None:
    bad = tmp_path / "units.csv"
    bad.write_text("level,code\n", encoding="utf-8")

    with pytest.raises(ValueError, match="header"):
        await load_admin_units(
            build_settings(database_url="postgresql+asyncpg://x@0.0.0.0:1/x"), bad
        )
