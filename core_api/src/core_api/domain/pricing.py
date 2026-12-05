"""PriceCalculator (B6 3-2 <<domain>>): the one place that decides what a product costs now, so
pages, cart, quote and order show the same number. `ProductRepository.search` repeats the rule
in SQL to filter and sort (plan C2 rule 2); a parity test holds them together.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class Promotion(Protocol):  # a row of `promotions` (B4)
    sale_price: int
    starts_at: datetime
    ends_at: datetime


class PriceCalculator:
    def effective_price(self, base: int, promotions: Iterable[Promotion], at: datetime) -> int:
        """The lowest sale price active at `at` (start included, end excluded), never above
        the base price."""
        active = (p.sale_price for p in promotions if p.starts_at <= at < p.ends_at)
        return min(base, min(active, default=base))


# --------------------------------------------------------------------------- promotions (UC22.2)


class PromotionState(StrEnum):
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"  # read-only (D15)


def promotion_state(starts_at: datetime, ends_at: datetime, at: datetime) -> PromotionState:
    """The window is half-open: it starts at `starts_at` and is over at `ends_at`."""
    if at < starts_at:
        return PromotionState.SCHEDULED
    return PromotionState.ACTIVE if at < ends_at else PromotionState.ENDED


class Window(Protocol):  # another promotion of the same product
    id: UUID
    starts_at: datetime
    ends_at: datetime


class PromotionRefused(Exception):
    """A field of the promotion breaks a rule (`VALIDATION_ERROR`); `message` is shown."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class PromotionOverlap(Exception):
    """`PROMOTION_OVERLAP`, naming the promotion it clashes with."""

    def __init__(self, promotion_id: UUID) -> None:
        super().__init__(f"overlaps promotion {promotion_id}")
        self.promotion_id = promotion_id


class PromotionRule:
    def check(
        self,
        base: int | None,
        sale: int,
        start: datetime,
        end: datetime,
        others: Iterable[Window],
    ) -> None:
        """A fixed sale price below the base price, over `[start, end)`, sharing no moment with
        another promotion of the product; windows that only touch are allowed (D15)."""
        if base is None:
            raise PromotionRefused("sale_price", "Sản phẩm chưa có giá gốc")
        if sale <= 0 or sale >= base:
            raise PromotionRefused("sale_price", "Giá khuyến mãi phải thấp hơn giá gốc")
        if start >= end:
            raise PromotionRefused("ends_at", "Ngày kết thúc phải sau ngày bắt đầu")
        clashing = sorted(
            (o for o in others if o.starts_at < end and start < o.ends_at),
            key=lambda o: (o.starts_at, str(o.id)),
        )
        if clashing:
            raise PromotionOverlap(clashing[0].id)
