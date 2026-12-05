"""Review rules (B1 UC11; B4 reviews; plan C9 rule 5, D11-D15): one review per order line, by the
signed-in owner of a delivered order, 1 to 5 stars, text optional, never edited."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

MIN_RATING = 1
MAX_RATING = 5
MAX_REVIEW_CHARS = 2000


class ReviewRefusal(StrEnum):
    """The B5 7-1 codes a refused review answers with."""

    REVIEW_NOT_ALLOWED = "REVIEW_NOT_ALLOWED"
    ALREADY_REVIEWED = "ALREADY_REVIEWED"


@dataclass(frozen=True)
class ReviewTarget:
    """What `ReviewRepository.eligible_item` found about one order of the buyer."""

    order_id: UUID
    order_status: str
    has_line: bool  # the order holds this variant
    reviewed: bool  # the line already has its review


class ReviewRule:
    DELIVERED = "DELIVERED"

    def check(self, target: ReviewTarget) -> ReviewRefusal | None:
        """None when the line may be reviewed. A later RETURNED keeps an existing review, but a
        new one needs the order delivered (D11)."""
        if target.order_status != self.DELIVERED or not target.has_line:
            return ReviewRefusal.REVIEW_NOT_ALLOWED
        if target.reviewed:
            return ReviewRefusal.ALREADY_REVIEWED
        return None


def short_author(full_name: str) -> str:
    """D13: the given name and the family initial: "Nguyễn Thị Anh" -> "Anh N." A one-word name
    stays as it is."""
    words = full_name.split()
    if not words:
        return ""
    if len(words) == 1:
        return words[0]
    return f"{words[-1]} {words[0][0].upper()}."


def rating_average(total: int, count: int) -> float | None:
    """D15: the mean of the visible ratings with one decimal, half up; None without reviews."""
    if count == 0:
        return None
    mean = Decimal(total) / Decimal(count)
    return float(mean.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
