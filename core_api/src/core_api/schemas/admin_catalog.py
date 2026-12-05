"""Staff and Admin DTOs for products, variants, photos, prices and promotions (B5 3-3, 3-4;
UC17, UC18, UC22; plan C8 section 2, ADR 0028).

Commands refuse members they do not know (`extra="forbid"`): a Staff `PATCH` that sends `price`,
or a variant `PATCH` that sends `stock`, is a 422 (UC17.2, UC17.3). Text is stored NFC.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, Any, ClassVar
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from core_api.domain.catalog import SKU_PATTERN, ImageKind, Missing, ProductStatus, Slot
from core_api.domain.pricing import PromotionState
from core_api.schemas.common import UtcDateTime

_NO_NUL = r"^[^\x00]*$"  # Postgres cannot store it
MAX_PRICE = 100_000_000  # plan C8 section 2


def _nfc(value: Any) -> Any:
    return unicodedata.normalize("NFC", value) if isinstance(value, str) else value


def _blank_is_none(value: Any) -> Any:
    """An emptied optional field of a form means "none"."""
    if isinstance(value, str) and not value.strip():
        return None
    return _nfc(value)


def _upper(value: Any) -> Any:
    return value.strip().upper() if isinstance(value, str) else value


def _lower(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


def _text(max_length: int, min_length: int = 1) -> Any:
    return StringConstraints(
        strip_whitespace=True, min_length=min_length, max_length=max_length, pattern=_NO_NUL
    )


Name = Annotated[str, BeforeValidator(_nfc), _text(200)]
Optional200 = Annotated[Annotated[str, _text(200)] | None, BeforeValidator(_blank_is_none)]
Description = Annotated[str, BeforeValidator(_nfc), _text(5000)]
Slug = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=220, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$"),
]
CategorySlug = Annotated[str, _text(120)]
Colour = Annotated[str, BeforeValidator(_nfc), _text(50)]
Size = Annotated[str, BeforeValidator(_nfc), _text(10)]
Hex = Annotated[str, BeforeValidator(_lower), StringConstraints(pattern=r"^#[0-9a-f]{6}$")]
Sku = Annotated[str, BeforeValidator(_upper), StringConstraints(pattern=SKU_PATTERN)]
Weight = Annotated[int, Field(gt=0, le=100_000)]
Price = Annotated[int, Field(strict=True, ge=1, le=MAX_PRICE)]


class _Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Patch(_Command):
    """Only the members sent change; those in `required` cannot be emptied."""

    required: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _no_nulls(self) -> _Patch:
        empty = sorted(n for n in self.model_fields_set & self.required if getattr(self, n) is None)
        if empty:
            raise ValueError(f"{empty[0]} cannot be null")
        return self


# --------------------------------------------------------------------------- products (UC17)


class ProductCreate(_Command):
    """`POST /admin/products`: HIDDEN, no price (UC17.1)."""

    name: Name
    name_vi: Optional200 = None
    slug: Slug | None = None  # made from `name` when left out
    category: CategorySlug
    size_chart_id: UUID | None = None
    description: Description
    material: Optional200 = None
    ai_generated: bool = False


class ProductPatch(_Patch):
    """`PATCH /admin/products/{id}` (UC17.2): any field of the creation, plus `status`."""

    required: ClassVar[frozenset[str]] = frozenset(
        {"name", "slug", "category", "description", "ai_generated", "status"}
    )

    name: Name | None = None
    name_vi: Optional200 = None
    slug: Slug | None = None
    category: CategorySlug | None = None
    size_chart_id: UUID | None = None
    description: Description | None = None
    material: Optional200 = None
    ai_generated: bool | None = None
    status: ProductStatus | None = None


class VariantCreate(_Command):
    """`POST /admin/products/{id}/variants` (UC17.3)."""

    color: Colour
    color_hex: Hex | None = None
    size: Size
    sku: Sku | None = None  # generated when left out (D7)
    weight_gram: Weight | None = None  # the category's default when left out (D10)
    stock: Annotated[int, Field(ge=0, le=100_000)] = 0


class VariantPatch(_Patch):
    """`PATCH /admin/variants/{id}`; the stock changes through UC19.2 only."""

    required: ClassVar[frozenset[str]] = frozenset({"sku", "weight_gram", "color", "size"})

    sku: Sku | None = None
    color_hex: Hex | None = None
    weight_gram: Weight | None = None
    color: Colour | None = None
    size: Size | None = None


class ImagePatch(_Patch):
    """`PATCH /admin/images/{id}`: its place, its colour (null: every colour), its kind."""

    required: ClassVar[frozenset[str]] = frozenset({"position", "kind"})

    position: Annotated[int, Field(ge=0, le=100)] | None = None
    color: Colour | None = None
    kind: ImageKind | None = None


class TryOnCmd(_Command):
    enabled: bool


# --------------------------------------------------------------------------- prices (UC22)


class PriceCmd(_Command):
    """`PUT /admin/products/{id}/price`: `publish: true` also shows it in the shop."""

    price: Price
    publish: bool = False


class PromotionCmd(_Command):
    sale_price: Price
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class PromotionPatch(_Patch):
    required: ClassVar[frozenset[str]] = frozenset({"sale_price", "starts_at", "ends_at"})

    sale_price: Price | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None


# --------------------------------------------------------------------------- answers


class AdminCategory(BaseModel):
    slug: str
    name: str
    slot: Slot


class AdminProductRow(BaseModel):
    id: UUID
    slug: str
    name: str
    name_vi: str | None
    category: AdminCategory
    status: ProductStatus
    price: int | None  # before promotions; None until an Admin sets it
    sale_price: int | None  # the effective price when a promotion lowers it now
    try_on_enabled: bool
    ai_generated: bool
    variant_count: int
    stock_total: int
    thumbnail_url: str | None
    updated_at: UtcDateTime


class AdminProductPage(BaseModel):
    items: list[AdminProductRow]
    page: int
    page_size: int
    total: int


class SizeChartRef(BaseModel):
    id: UUID
    name: str


class SizeChartList(BaseModel):
    items: list[SizeChartRef]


class AdminVariant(BaseModel):
    id: UUID
    sku: str
    color: str
    color_hex: str | None
    size: str
    weight_gram: int
    stock: int
    has_history: bool  # order lines or ledger rows: not deletable, colour and size fixed


class AdminImage(BaseModel):
    id: UUID
    url: str
    color: str | None  # None: every colour
    kind: ImageKind
    position: int  # within its colour, from 0
    is_tryon_reference: bool  # some colour is tried on from it (ADR 0003)


class AdminImageList(BaseModel):
    items: list[AdminImage]


class ColourOut(BaseModel):
    color: str
    color_hex: str | None
    has_reference: bool  # a try-on reference photo exists for it


class AdminProduct(AdminProductRow):
    description: str
    material: str | None
    size_chart: SizeChartRef | None
    variants: list[AdminVariant]  # by colour, then size
    images: list[AdminImage]  # by colour, then position; the first is the thumbnail
    colours: list[ColourOut]  # in the order of their first SKU
    publish_missing: list[Missing]  # empty when it could be published
    can_delete: bool  # no order lines and no ledger rows (D5)


class PromotionOut(BaseModel):
    id: UUID
    product_id: UUID
    sale_price: int
    starts_at: UtcDateTime
    ends_at: UtcDateTime
    state: PromotionState


class PromotionList(BaseModel):
    items: list[PromotionOut]
