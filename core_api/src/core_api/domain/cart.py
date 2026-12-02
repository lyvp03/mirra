"""CartRules (UC06, BR05, BR06; plan C4 rules 4, 5). The cart reserves nothing: stock is checked
when a line is raised and when an order is placed."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from uuid import UUID

MAX_QUANTITY = 10  # per line (BR05)
MAX_MERGE_LINES = 50  # lines of one browser cart (plan C4 rule 6)


@dataclass(frozen=True)
class CartLine:
    """A variant and how many (B6 `CartLine`)."""

    variant_id: UUID
    quantity: int


class CartRules:
    def is_valid_quantity(self, quantity: int) -> bool:
        return 1 <= quantity <= MAX_QUANTITY

    def beyond_stock(self, old: int, new: int, stock: int) -> bool:
        """Raising a line beyond the stock is refused; lowering never is, so a line left above
        the stock can be brought down. `old` is 0 for a new line."""
        return new > old and new > stock

    def increased(self, old: int, extra: int) -> int:
        return min(old + extra, MAX_QUANTITY)

    def merged(self, existing: Mapping[UUID, int], lines: Iterable[CartLine]) -> dict[UUID, int]:
        """The new quantity of every variant in `lines`: duplicates and the existing line summed,
        capped at the maximum (UC06.3)."""
        result: dict[UUID, int] = {}
        for line in lines:
            old = result.get(line.variant_id, existing.get(line.variant_id, 0))
            result[line.variant_id] = self.increased(old, line.quantity)
        return result
