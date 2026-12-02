"""Cart DTOs (B5 3-2; plan C4 section 2; ADR 0021). Money is an integer in VND."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from core_api.domain.cart import MAX_MERGE_LINES, MAX_QUANTITY

Quantity = Annotated[int, Field(strict=True, ge=1, le=MAX_QUANTITY)]


class CartQuantityIn(BaseModel):
    """PUT /cart/items/{variant_id}: sets the quantity, never adds to it (B7 4-6)."""

    quantity: Quantity


class MergeLineIn(BaseModel):
    variant_id: UUID
    quantity: Quantity


class MergeIn(BaseModel):
    """POST /cart/merge: the lines of the browser cart (UC06.3)."""

    lines: Annotated[list[MergeLineIn], Field(max_length=MAX_MERGE_LINES)]


class CartLineOut(BaseModel):
    variant_id: UUID
    product_id: UUID
    product_slug: str
    product_name: str
    color: str
    size: str
    quantity: int
    unit_price: int | None  # the effective price now; None when not purchasable
    original_price: int | None  # the list price, before promotions; None when unpriced
    in_stock: bool  # stock >= quantity
    available: int | None  # the stock when it is below the quantity, for "Chỉ còn n"
    purchasable: bool  # the product is published and priced
    thumbnail_url: str | None


class CartOut(BaseModel):
    items: list[CartLineOut]
    subtotal: int  # purchasable lines only


class SkippedLine(BaseModel):
    variant_id: UUID
    reason: str  # NOT_FOUND or PRODUCT_UNAVAILABLE


class MergeOut(CartOut):
    skipped: list[SkippedLine]
