"""GET /provinces and /provinces/{code}/wards (B5 3-1; UC04, UC07): public, cached for a day."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from core_api.api.deps import get_admin_unit_service
from core_api.schemas.admin_units import AdminUnitList
from core_api.services.admin_units import AdminUnitService

router = APIRouter(tags=["account"])
Units = Annotated[AdminUnitService, Depends(get_admin_unit_service)]
CACHE = "public, max-age=86400"  # the list changes only with a new seed file


@router.get("/provinces")
async def provinces(units: Units, response: Response) -> AdminUnitList:
    items = await units.list_provinces()
    response.headers["Cache-Control"] = CACHE
    return AdminUnitList(items=items)


@router.get("/provinces/{code}/wards")
async def wards(
    units: Units,
    response: Response,
    code: Annotated[str, Path(max_length=10, pattern=r"^[0-9A-Za-z]+$")],
) -> AdminUnitList:
    items = await units.list_wards(code)
    response.headers["Cache-Control"] = CACHE
    return AdminUnitList(items=items)
