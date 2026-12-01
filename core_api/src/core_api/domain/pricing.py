"""PriceCalculator (B6 3-2 <<domain>>): the one place that decides what a product costs now, so
pages, cart, quote and order show the same number. `ProductRepository.search` repeats the rule
in SQL to filter and sort (plan C2 rule 2); a parity test holds them together.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol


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
