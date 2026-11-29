"""Tool results and UI cards (B7 4-3). Cards travel to the browser (SSE card.*) and into
chat_messages.cards; `content` is the text the model reads.

OutfitCard joins the `Card` union in P5 (UC31).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ProductCardItem(BaseModel):  # B7 4-3
    product_id: UUID  # for the web only: tool arguments use slugs
    slug: str
    name: str
    thumbnail_url: str
    price: int  # effective price when the answer was made (VND)
    sale_price: int | None
    in_stock: bool
    try_on_enabled: bool  # the web shows the try-on button to Customers only


class ProductsCard(BaseModel):
    type: Literal["products"] = "products"
    items: list[ProductCardItem]
    action: Literal["view", "open_tryon"] = "view"


Card = ProductsCard


class ToolResult(BaseModel):
    content: str
    card: Card | None = None
