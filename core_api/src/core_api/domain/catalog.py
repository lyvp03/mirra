"""Catalog rules (B1 6-2, B4 products and its tables, B5 3-2, ADR 0016)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

MAX_IDS = 30  # B5 3-2
PRODUCTS_BUCKET = "products"  # read by anyone (B5 1-2)


class Slot(StrEnum):
    """Where a category is worn; ACCESSORY has no try-on and joins no set (B4)."""

    TOP = "TOP"
    BOTTOM = "BOTTOM"
    ONE_PIECE = "ONE_PIECE"
    OTHER = "OTHER"
    ACCESSORY = "ACCESSORY"


class ImageKind(StrEnum):
    MODEL = "MODEL"
    FLAT_LAY = "FLAT_LAY"


class ProductStatus(StrEnum):
    HIDDEN = "HIDDEN"
    PUBLISHED = "PUBLISHED"


class ProductSort(StrEnum):
    CHEAPEST = "price"
    DEAREST = "-price"
    NEWEST = "-created_at"


@dataclass(frozen=True)
class ProductFilter:
    """What `GET /products` was asked for. Prices are effective prices (plan C2 rule 2)."""

    q: str = ""
    categories: tuple[str, ...] = ()  # any of them (ADR 0016)
    color: str | None = None  # color, size and in_stock hold for the same variant
    size: str | None = None
    price_min: int | None = None
    price_max: int | None = None
    in_stock: bool = False
    on_sale: bool = False
    try_on: bool = False
    ids: tuple[UUID, ...] | None = None  # None: not asked for; empty: nothing matches
    sort: ProductSort = ProductSort.NEWEST
    page_size: int = 20


_LETTER_SIZES = ("XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL")


def size_order(size: str) -> tuple[int, int, str]:
    """Sort key: letter sizes small to large, then numbers, then anything else by name."""
    name = size.strip().upper()
    if name in _LETTER_SIZES:
        return (0, _LETTER_SIZES.index(name), name)
    if name.isdigit():
        return (1, int(name), name)
    return (2, 0, name)


def low_stock(stock: int, threshold: int) -> int | None:
    """The number to show as "only n left" (ADR 0016): only when it is small."""
    return stock if 0 < stock <= threshold else None


class Variant(Protocol):  # a row of `product_variants` (B4)
    sku: str
    color: str


class Image(Protocol):  # a row of `product_images` (B4)
    color: str | None
    position: int
    object_key: str


def colour_order(variants: Iterable[Variant]) -> list[str]:
    """Colours in the order of their first SKU: the first colour's main photo leads."""
    return list(dict.fromkeys(v.color for v in sorted(variants, key=lambda v: v.sku)))


def ordered_images[I: Image](images: Iterable[I], colours: list[str]) -> list[I]:
    """By colour, then position; photos for every colour come last. The first is the
    product's thumbnail."""
    rank = {color: position for position, color in enumerate(colours)}
    return sorted(images, key=lambda i: (rank.get(i.color, len(rank)), i.position, i.object_key))
