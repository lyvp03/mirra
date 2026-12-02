"""Tool results and UI cards (B7 4-3). Cards travel to the browser (SSE card.*) and into
chat_messages.cards; `content` is the text the model reads.
"""

from __future__ import annotations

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


Card = Annotated[ProductsCard | OutfitCard, Field(discriminator="type")]


class ToolResult(BaseModel):
    content: str
    card: Card | None = None
