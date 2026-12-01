"""What the seed puts into the catalog (B4 8-3, ADR 0003; plan C2 section 2)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from itertools import zip_longest
from typing import Any

from core_api.domain.catalog import Slot
from core_api.domain.events import FaqKind

# The namespace of scripts/build_fixtures.py: core and ai_service's fake give a product one id.
NAMESPACE = uuid.UUID("b7e0c1d2-5a4f-4e8b-9c3d-1f2a6b8d0e11")

WEIGHT_GRAM: Mapping[str, int] = {  # B4 8-3, by category
    "ao-so-mi-ao-kieu": 200,
    "ao-thun-croptop": 180,
    "ao-len-cardigan": 350,
    "quan": 400,
    "chan-vay": 300,
    "dam-vay-lien": 350,
    "jumpsuit": 450,
    "ao-khoac": 600,
    "giay-dep": 700,
    "tui-xach": 500,
}

_VIETNAM = timezone(timedelta(hours=7))
# The catalog dates from 24 November; its promotions run to the end of 2027.
CATALOG_DATE = datetime(2026, 11, 24, tzinfo=_VIETNAM)
PROMOTION_END = datetime(2028, 1, 1, tzinfo=_VIETNAM)


def seed_id(*parts: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, ":".join(parts))


@dataclass(frozen=True)
class SeedCategory:
    slug: str
    name: str
    slot: Slot


@dataclass(frozen=True)
class SeedSizeChart:
    key: str
    name: str
    measurements: dict[str, Any]


@dataclass(frozen=True)
class SeedVariant:
    sku: str
    color: str
    color_hex: str | None
    size: str
    stock: int


@dataclass(frozen=True)
class SeedImage:
    color: str | None
    object_key: str


@dataclass(frozen=True)
class SeedProduct:
    slug: str
    name: str
    name_vi: str | None
    category: str  # slug
    size_chart: str | None  # key
    description: str
    material: str | None
    price: int
    sale_price: int | None
    variants: tuple[SeedVariant, ...]
    images: tuple[SeedImage, ...]  # per colour the main photo first


@dataclass(frozen=True)
class SeedFaq:
    key: str  # the policy's slug or the question's id in the archive
    kind: FaqKind
    question: str
    answer: str


# The archive states a flat shipping fee, against B5 7-2 (shipping.tiers, weight_surcharge,
# free_rules): B5 wins (roadmap D8). scripts/build_fixtures.py applies the same correction.
_SHIPPING_FEES = (
    "Phí giao hàng tính theo khoảng cách từ kho đến địa chỉ nhận: đến 10 km 18.000đ, đến 30 km "
    "25.000đ, đến 150 km 30.000đ, đến 500 km 35.000đ, xa hơn 40.000đ; đơn trên 1 kg cộng 5.000đ "
    "cho mỗi 500 g tiếp theo. Miễn phí giao hàng cho đơn từ 499.000đ trong phạm vi 30 km, hoặc "
    "từ 799.000đ trên toàn quốc"
)
_WRONG_SHIPPING = (
    "Phí giao hàng mặc định 30.000đ; miễn phí giao hàng cho đơn từ 500.000đ",
    "Phí 30.000đ; miễn phí cho đơn từ 500.000đ",
)


def correct_shipping(faqs: list[SeedFaq]) -> list[SeedFaq]:
    """Each wrong sentence must be found exactly once: otherwise the data changed and the
    correction has to be looked at again."""
    for wrong in _WRONG_SHIPPING:
        if sum(faq.answer.count(wrong) for faq in faqs) != 1:
            raise ValueError(f"Check the shipping correction, not found once: {wrong!r}")
        faqs = [replace(f, answer=f.answer.replace(wrong, _SHIPPING_FEES)) for f in faqs]
    return faqs


@dataclass(frozen=True)
class SeedCatalog:
    categories: tuple[SeedCategory, ...]  # in menu order
    size_charts: tuple[SeedSizeChart, ...]
    products: tuple[SeedProduct, ...]
    photos: Mapping[str, bytes]  # object key -> content, one per distinct photo
    faqs: tuple[SeedFaq, ...] = ()


def newest_first(catalog: SeedCatalog) -> list[SeedProduct]:
    """One product of each category in turn: the archive is grouped by category, so "newest"
    would otherwise show one kind only."""
    groups = [[p for p in catalog.products if p.category == c.slug] for c in catalog.categories]
    return [product for turn in zip_longest(*groups) for product in turn if product]
