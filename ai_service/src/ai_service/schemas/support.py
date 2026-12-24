"""Support code DTOs (ADR 0046). Staff read the conversation, never its traces, costs or flags."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ai_service.schemas.chat import MessageOut


class SupportCodeOut(BaseModel):
    code: str  # `XXXX-XXXX`


class _Fact(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProductFactOut(_Fact):
    slug: str
    name: str


class OutfitItemFactOut(_Fact):
    slug: str
    name: str
    color: str


class OutfitFactOut(_Fact):
    items: list[OutfitItemFactOut]


class CartActionFactOut(_Fact):
    slug: str
    name: str | None
    color: str
    size: str
    quantity: int
    status: Literal["PENDING", "CONFIRMED", "REJECTED", "EXPIRED"]


class SupportFactsOut(_Fact):
    products: list[ProductFactOut]
    outfits: list[OutfitFactOut]
    cart_actions: list[CartActionFactOut]
    order_codes: list[str]


class SupportConversationInfo(BaseModel):
    actor_role: Literal["GUEST", "CUSTOMER"]
    user_id: UUID | None  # a Customer's account, for the customer page; never a guest session
    created_at: datetime
    last_message_at: datetime | None
    message_count: int


class SupportConversationOut(BaseModel):
    code: str  # `XXXX-XXXX`
    conversation: SupportConversationInfo
    facts: SupportFactsOut
    messages: list[MessageOut]  # as the customer saw them
