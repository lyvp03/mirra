"""/admin/settings and /admin/size-charts/{id} (B5 3-4, 7-2; UC27; plan C9 rule 1, D20-D23).
Admin only; Staff get FORBIDDEN, guests UNAUTHENTICATED."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query

from core_api.api.deps import get_catalog_service, get_settings_service, require_role
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.settings import (
    SettingHistoryPage,
    SettingList,
    SettingOut,
    SettingPut,
    SizeChartDetail,
    SizeChartPut,
)
from core_api.services.catalog import CatalogService
from core_api.services.settings import SettingsService

router = APIRouter(prefix="/admin", tags=["admin"])
Settings_ = Annotated[SettingsService, Depends(get_settings_service)]
Catalog = Annotated[CatalogService, Depends(get_catalog_service)]
AdminUser = Annotated[CurrentUser, Depends(require_role(Role.ADMIN))]
Key = Annotated[str, Path(max_length=50, pattern=r"^[a-z_.]+$")]


@router.get("/settings")
async def list_settings(user: AdminUser, settings: Settings_) -> SettingList:
    """Every key with its value, default, JSON Schema and last change (D21)."""
    return await settings.list_all()


@router.put("/settings/{key}")
async def put_setting(
    key: Key, body: SettingPut, user: AdminUser, settings: Settings_
) -> SettingOut:
    """Raising `photo.retention_days` needs a newer `terms_version` in the same request (D20):
    INVALID_SETTING_VALUE with `reason: TERMS_BUMP_REQUIRED` otherwise."""
    return await settings.update(key, body.value, user, body.terms_version)


@router.get("/settings/{key}/history")
async def setting_history(
    key: Key,
    user: AdminUser,
    settings: Settings_,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> SettingHistoryPage:
    found = await settings.history(key, page, page_size)
    return SettingHistoryPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.get("/size-charts/{id}")
async def get_size_chart(id: UUID, user: AdminUser, catalog: Catalog) -> SizeChartDetail:
    return await catalog.get_size_chart(id)


@router.put("/size-charts/{id}")
async def put_size_chart(
    id: UUID, body: SizeChartPut, user: AdminUser, catalog: Catalog
) -> SizeChartDetail:
    return await catalog.update_size_chart(id, body, user)
