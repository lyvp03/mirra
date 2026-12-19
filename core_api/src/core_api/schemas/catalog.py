"""Catalog DTOs (B5 3-2; plan C2 section 3; ADR 0016).

Stock is never listed: only whether a variant can be bought, and on a product's own page how
few are left. Money is an integer in VND; image URLs are complete.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core_api.domain.catalog import ImageKind, Slot


class CategoryOut(BaseModel):
    slug: str
    name: str
    slot: Slot


class CategoryList(BaseModel):
    items: list[CategoryOut]


class ImageOut(BaseModel):
    url: str
    color: str | None  # None: shown for every colour
    kind: ImageKind
    position: int  # within its colour; 0 is the main photo


class CardVariant(BaseModel):
    id: UUID
    color: str
    color_hex: str | None
    size: str
    in_stock: bool
    effective_price: int


class DetailVariant(CardVariant):
    low_stock: int | None  # the stock when 1..threshold (ADR 0016)


class ProductCard(BaseModel):
    id: UUID
    slug: str
    name: str
    name_vi: str | None
    category: str  # slug
    description: str
    material: str | None
    price: int  # before any promotion
    sale_price: int | None  # None without an active promotion
    try_on_enabled: bool
    rating_avg: float | None  # visible reviews, one decimal; None without any (D15)
    rating_count: int
    sold_count: int  # units on delivered orders (ADR 0038)
    variants: list[CardVariant]  # by colour, then size
    images: list[ImageOut]  # by colour, then position; the first is the thumbnail


class SizeChartOut(BaseModel):
    name: str
    measurements: dict[str, Any]  # {"measures": [...], "rows": [{"size": ..., ...}]}


class ProductDetail(ProductCard):
    variants: list[DetailVariant]
    size_chart: SizeChartOut | None


class ProductPage(BaseModel):
    """The B5 1-3 list answer."""

    items: list[ProductCard]
    page: int
    page_size: int
    total: int


class PublicSettings(BaseModel):
    settings: dict[str, Any]  # the public keys of B5 7-2
