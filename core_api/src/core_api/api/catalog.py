"""The public catalog and settings (B5 3-1, 3-2; UC05; ADR 0016)."""

from __future__ import annotations

import unicodedata
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query

from core_api.api.deps import get_catalog_service, get_settings_service
from core_api.core.errors import AppError, FieldError
from core_api.domain.catalog import MAX_IDS, ProductFilter, ProductSort
from core_api.schemas.catalog import CategoryList, ProductDetail, ProductPage, PublicSettings
from core_api.services.catalog import CatalogService
from core_api.services.settings import SettingsService

router = APIRouter(tags=["catalog"])
Catalog = Annotated[CatalogService, Depends(get_catalog_service)]

_NO_NUL = r"^[^\x00]*$"  # Postgres cannot store it
_MAX_PRICE = 2_000_000_000  # the column is a 32-bit integer
Price = Annotated[int | None, Query(ge=0, le=_MAX_PRICE)]
Name = Annotated[str | None, Query(max_length=50, pattern=_NO_NUL)]


@router.get("/categories")
async def categories(catalog: Catalog) -> CategoryList:
    return CategoryList(items=await catalog.list_categories())


def product_filter(
    q: Annotated[str, Query(max_length=100, pattern=_NO_NUL)] = "",
    category: Annotated[str, Query(max_length=500, pattern=_NO_NUL)] = "",
    color: Name = None,
    size: Annotated[str | None, Query(max_length=10, pattern=_NO_NUL)] = None,
    price_min: Price = None,
    price_max: Price = None,
    in_stock: bool = False,
    on_sale: bool = False,
    try_on: bool = False,
    ids: Annotated[str | None, Query(max_length=MAX_IDS * 40)] = None,
    sort: ProductSort = ProductSort.NEWEST,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProductFilter:
    return ProductFilter(
        q=q,
        categories=tuple(slug for slug in category.split(",") if slug),
        color=_composed(color),
        size=_composed(size),
        price_min=price_min,
        price_max=price_max,
        in_stock=in_stock,
        on_sale=on_sale,
        try_on=try_on,
        ids=None if ids is None else _ids(ids),
        sort=sort,
        page_size=page_size,
    )


def _composed(value: str | None) -> str | None:
    """As the catalog stores text, also when typed with separate accents."""
    return unicodedata.normalize("NFC", value) if value else None


def _ids(raw: str) -> tuple[UUID, ...]:
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    try:
        if len(parts) > MAX_IDS:
            raise ValueError(f"at most {MAX_IDS} ids")
        return tuple(UUID(part) for part in parts)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", errors=[FieldError("ids", str(exc))]) from exc


@router.get("/products")
async def products(
    catalog: Catalog,
    wanted: Annotated[ProductFilter, Depends(product_filter)],
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
) -> ProductPage:
    found = await catalog.list_products(wanted, page)
    return ProductPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.get("/products/{slug}")
async def product(
    catalog: Catalog, slug: Annotated[str, Path(max_length=220, pattern=_NO_NUL)]
) -> ProductDetail:
    return await catalog.get_product(slug)


@router.get("/settings/public")
async def public_settings(
    settings: Annotated[SettingsService, Depends(get_settings_service)],
) -> PublicSettings:
    return PublicSettings(settings=await settings.public())
