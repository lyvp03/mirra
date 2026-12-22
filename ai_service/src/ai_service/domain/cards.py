"""Tool results and UI cards (B7 4-3). Cards travel to the browser (SSE card.*) and into
chat_messages.cards; `content` is the text the model reads.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ProductCardItem(BaseModel):  # B7 4-3
    product_id: UUID  # for the web only: tool arguments use slugs
    slug: str
    name: str
    thumbnail_url: str
    price: int  # effective price when the answer was made (VND)
    # Core's price before any promotion: with a sale_price the web shows it struck through. An
    # addition to B7 4-3, whose `price` alone loses it.
    original_price: int
    sale_price: int | None
    in_stock: bool
    try_on_enabled: bool  # the web shows the try-on button to Customers only


class ProductsCard(BaseModel):
    type: Literal["products"] = "products"
    items: list[ProductCardItem]
    action: Literal["view", "open_tryon"] = "view"


class OutfitItem(BaseModel):  # variant level: trying on a set needs variant ids (UC32)
    variant_id: UUID
    product_slug: str
    name: str
    color: str
    price: int
    image_url: str
    in_stock: bool
    try_on_enabled: bool


class OutfitSet(BaseModel):
    index: int
    reason: str
    items: list[OutfitItem]  # 1 top + 1 bottom (BR20)


class OutfitCard(BaseModel):
    type: Literal["outfit"] = "outfit"
    outfit_id: UUID  # = outfit_suggestions.id
    sets: list[OutfitSet]  # 1-3 sets


class OrderCardItem(BaseModel):  # ADR 0043: a row of the back office's order table
    id: UUID
    code: str
    status: str
    created_at: datetime
    total: int
    item_count: int
    receiver_name: str
    receiver_phone: str
    payment_method: str
    payment_status: str
    is_guest: bool
    # BR13: a guest's COD order must be phoned before it is confirmed and has not been.
    needs_call: bool


class OrdersCard(BaseModel):
    type: Literal["orders"] = "orders"
    items: list[OrderCardItem]
    total: int  # every order the filter matches, not only the rows shown
    status: str | None = None  # the filter, for the web's "see all" link
    q: str | None = None


class StockCardItem(BaseModel):  # ADR 0043
    variant_id: UUID
    product_id: UUID
    sku: str
    product_name: str
    color: str
    size: str
    stock: int


class StockCard(BaseModel):
    type: Literal["stock"] = "stock"
    items: list[StockCardItem]
    total: int


Card = Annotated[ProductsCard | OutfitCard | OrdersCard | StockCard, Field(discriminator="type")]


class ToolResult(BaseModel):
    content: str
    card: Card | None = None
