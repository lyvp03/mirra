"""Outfit and try-on rules (B6 4-1, 4-2 <<domain>>): SetRule (BR20) and the request types.

`SetRule` is shared by outfit suggestions, set try-on (UC32) and webcam (UC33).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from ai_service.domain.cards import OutfitCard

TOP, BOTTOM = "TOP", "BOTTOM"
PARTNER_SLOT = {TOP: BOTTOM, BOTTOM: TOP}

INVALID_SET = "INVALID_SET"
TRYON_NOT_AVAILABLE = "TRYON_NOT_AVAILABLE"
SET_UNAVAILABLE = "SET_UNAVAILABLE"


@dataclass(frozen=True)
class VariantInfo:
    """One item of core's GET /internal/v1/variants (B5 4-2)."""

    variant_id: UUID
    product_id: UUID
    product_name: str
    slot: str
    color: str
    size: str
    effective_price: int
    in_stock: bool
    published: bool
    try_on_enabled: bool
    tryon_image_url: str | None

    @classmethod
    def from_core(cls, item: dict[str, Any]) -> VariantInfo:
        return cls(
            **{
                **item,
                "variant_id": UUID(item["variant_id"]),
                "product_id": UUID(item["product_id"]),
            }
        )

    @property
    def can_try_on(self) -> bool:
        return self.published and self.try_on_enabled and self.tryon_image_url is not None


class SetRuleViolation(Exception):
    """`code` is the B5 error code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class SetRule:
    def validate(self, items: Sequence[VariantInfo]) -> None:
        """BR20: exactly one top and one bottom, both tried on and in stock."""
        if sorted(item.slot for item in items) != [BOTTOM, TOP]:
            raise SetRuleViolation(INVALID_SET, "A set is one top and one bottom")
        for item in items:
            if not item.can_try_on:
                raise SetRuleViolation(
                    TRYON_NOT_AVAILABLE, f"{item.product_name} cannot be tried on"
                )
        for item in items:
            if not item.in_stock:
                raise SetRuleViolation(SET_UNAVAILABLE, f"{item.product_name} is sold out")


@dataclass(frozen=True)
class OutfitRequest:
    conversation_id: UUID
    slug: str  # the anchor item
    color: str
    occasion: str | None = None
    budget_max: int | None = None
    # ADR 0048: the other item, when the customer already settled on both.
    partner_slug: str | None = None
    partner_color: str | None = None


@dataclass(frozen=True)
class OutfitResult:
    """`card` is None when no set qualifies; `message` then says which condition failed."""

    message: str
    card: OutfitCard | None = None


class OutfitSuggester(Protocol):  # implemented by services.outfit.OutfitService (plan D6)
    async def propose(self, request: OutfitRequest, access_token: str | None) -> OutfitResult: ...
