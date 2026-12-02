"""AdminUnitService (not in B6; plan C4 section 9): the public lists of provinces and wards."""

from __future__ import annotations

from collections.abc import Callable

from core_api.core.errors import AppError
from core_api.core.uow import UnitOfWork
from core_api.repositories.admin_units import AdminUnitRepository
from core_api.schemas.admin_units import AdminUnitOut


class AdminUnitService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    async def list_provinces(self) -> list[AdminUnitOut]:
        async with self._uow_factory() as uow:
            found = await AdminUnitRepository(uow.session).provinces()
            return [AdminUnitOut(code=p.code, name=p.name) for p in found]

    async def list_wards(self, province_code: str) -> list[AdminUnitOut]:
        async with self._uow_factory() as uow:
            repo = AdminUnitRepository(uow.session)
            if await repo.get_province(province_code) is None:
                raise AppError("NOT_FOUND", "No such province")
            return [
                AdminUnitOut(code=w.code, name=w.name) for w in await repo.wards_of(province_code)
            ]
