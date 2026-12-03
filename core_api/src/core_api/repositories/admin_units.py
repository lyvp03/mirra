"""AdminUnitRepository: provinces and wards (B4 4.3; plan C4 section 1). It never commits."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.domain.admin_units import ProvinceRecord, WardRecord
from core_api.models.admin_units import Province, Ward

CHUNK = 1000  # rows per statement: far below the driver's limit of parameters


class AdminUnitRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def provinces(self) -> list[Province]:
        query = select(Province).order_by(Province.name, Province.code)
        return list(await self._session.scalars(query))

    async def get_province(self, code: str) -> Province | None:
        return await self._session.get(Province, code)

    async def wards_of(self, province_code: str) -> list[Ward]:
        query = (
            select(Ward).where(Ward.province_code == province_code).order_by(Ward.name, Ward.code)
        )
        return list(await self._session.scalars(query))

    async def ward_in_province(self, ward_code: str, province_code: str) -> Ward | None:
        """The ward, when it exists and lies in that province (UC04.2)."""
        query = select(Ward).where(Ward.code == ward_code, Ward.province_code == province_code)
        return await self._session.scalar(query)

    async def ward_with_names(self, code: str) -> tuple[Ward, str] | None:
        """The ward (centre included, for the shipping distance) and its province's name."""
        query = (
            select(Ward, Province.name)
            .join(Province, Province.code == Ward.province_code)
            .where(Ward.code == code)
        )
        row = (await self._session.execute(query)).one_or_none()
        return None if row is None else (row[0], row[1])

    async def get_wards(self, codes: Sequence[str]) -> dict[str, Ward]:
        found = await self._session.scalars(select(Ward).where(Ward.code.in_(codes)))
        return {ward.code: ward for ward in found}

    async def province_names(self, codes: Sequence[str]) -> dict[str, str]:
        rows = await self._session.execute(
            select(Province.code, Province.name).where(Province.code.in_(codes))
        )
        return dict(rows.all())

    async def province_rows(self) -> dict[str, tuple]:
        rows = await self._session.execute(select(Province.code, Province.name))
        return {code: (name,) for code, name in rows}

    async def ward_rows(self) -> dict[str, tuple]:
        rows = await self._session.execute(
            select(Ward.code, Ward.province_code, Ward.name, Ward.lat, Ward.lng)
        )
        return {row[0]: tuple(row[1:]) for row in rows}

    async def upsert_provinces(self, records: Sequence[ProvinceRecord]) -> None:
        """Insert by code, or rename; never deletes."""
        for start in range(0, len(records), CHUNK):
            chunk = records[start : start + CHUNK]
            statement = insert(Province).values([{"code": r.code, "name": r.name} for r in chunk])
            await self._session.execute(
                statement.on_conflict_do_update(
                    index_elements=[Province.code], set_={"name": statement.excluded.name}
                )
            )

    async def upsert_wards(self, records: Sequence[WardRecord]) -> None:
        """Insert by code, or update the rest; never deletes."""
        for start in range(0, len(records), CHUNK):
            statement = insert(Ward).values(
                [
                    {
                        "code": r.code,
                        "province_code": r.province_code,
                        "name": r.name,
                        "lat": r.lat,
                        "lng": r.lng,
                    }
                    for r in records[start : start + CHUNK]
                ]
            )
            changed = {c: statement.excluded[c] for c in ("province_code", "name", "lat", "lng")}
            await self._session.execute(
                statement.on_conflict_do_update(index_elements=[Ward.code], set_=changed)
            )
