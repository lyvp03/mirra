"""StockPolicy (B6 3-3 <<domain>>): the one place that changes a variant's stock, and the ledger
row that goes with every change (B4 6-2). The service locks the rows (`VariantRepository.lock_many`)
and writes the drafts in the same transaction; the DB `CHECK stock >= 0` is the last guard."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class LedgerReason(StrEnum):
    """B4 `inventory_ledger.reason`."""

    RECEIVE = "RECEIVE"  # goods in (UC19.2)
    ADJUST = "ADJUST"  # count correction, goods back from a cancelled shipment (UC19.2, UC23.1)
    ORDER_PLACED = "ORDER_PLACED"
    ORDER_CANCELLED = "ORDER_CANCELLED"
    RETURNED = "RETURNED"


_GIVE_BACK = frozenset({LedgerReason.ORDER_CANCELLED, LedgerReason.RETURNED})
_MANUAL = frozenset({LedgerReason.RECEIVE, LedgerReason.ADJUST})


@dataclass(frozen=True)
class LedgerDraft:
    """A row of `inventory_ledger` before it is written."""

    variant_id: UUID
    delta: int  # negative: out
    reason: LedgerReason
    order_id: UUID | None = None
    actor_id: UUID | None = None
    note: str | None = None


class InsufficientStock(Exception):
    """A line wants more than the variant has (`OUT_OF_STOCK`, B5 7-1)."""

    def __init__(self, variant_id: UUID, available: int) -> None:
        super().__init__(f"variant {variant_id}: {available} available")
        self.variant_id = variant_id
        self.available = available


class StockRow(Protocol):  # a locked row of `product_variants`
    id: UUID
    stock: int


class StockLine(Protocol):  # a `CartLine` or a row of `order_items`
    variant_id: UUID
    quantity: int


def _wanted(lines: Iterable[StockLine]) -> dict[UUID, int]:
    """Quantity per variant, lines of one variant summed, in order of first appearance."""
    wanted: dict[UUID, int] = {}
    for line in lines:
        if line.quantity <= 0:
            raise ValueError(f"variant {line.variant_id}: a line holds at least one unit")
        wanted[line.variant_id] = wanted.get(line.variant_id, 0) + line.quantity
    return wanted


def _by_id(variants: Iterable[StockRow], wanted: Iterable[UUID]) -> dict[UUID, StockRow]:
    rows = {variant.id: variant for variant in variants}
    missing = [variant_id for variant_id in wanted if variant_id not in rows]
    if missing:
        raise ValueError(f"variants not locked: {missing}")
    return rows


class StockPolicy:
    def take(
        self,
        variants: Iterable[StockRow],
        lines: Iterable[StockLine],
        *,
        order_id: UUID | None = None,
        actor_id: UUID | None = None,
    ) -> list[LedgerDraft]:
        """Takes every line out of the locked rows, or none: the first line short of stock
        raises `InsufficientStock` with what is left, before anything changes (UC07 2a)."""
        wanted = _wanted(lines)
        rows = _by_id(variants, wanted)
        for variant_id, quantity in wanted.items():
            if rows[variant_id].stock < quantity:
                raise InsufficientStock(variant_id, rows[variant_id].stock)
        for variant_id, quantity in wanted.items():
            rows[variant_id].stock -= quantity
        return [
            LedgerDraft(variant_id, -quantity, LedgerReason.ORDER_PLACED, order_id, actor_id)
            for variant_id, quantity in wanted.items()
        ]

    def give_back(
        self,
        variants: Iterable[StockRow],
        items: Iterable[StockLine],
        reason: LedgerReason,
        *,
        order_id: UUID | None = None,
        actor_id: UUID | None = None,
    ) -> list[LedgerDraft]:
        """Puts the lines of a cancelled or returned order back (B6 3-3-1 "Trả tồn")."""
        if reason not in _GIVE_BACK:
            raise ValueError(f"{reason} is not a reason to give stock back")
        wanted = _wanted(items)
        rows = _by_id(variants, wanted)
        for variant_id, quantity in wanted.items():
            rows[variant_id].stock += quantity
        return [
            LedgerDraft(variant_id, quantity, reason, order_id, actor_id)
            for variant_id, quantity in wanted.items()
        ]

    def adjust(
        self,
        variant: StockRow,
        delta: int,
        *,
        reason: LedgerReason = LedgerReason.ADJUST,
        actor_id: UUID | None = None,
        note: str | None = None,
    ) -> LedgerDraft:
        """A manual change (UC19.2); the stock never goes below zero (`INVALID_QUANTITY`)."""
        if delta == 0:
            raise ValueError("an adjustment changes the stock")
        if reason not in _MANUAL:
            raise ValueError(f"{reason} is not a manual reason")
        if variant.stock + delta < 0:
            raise InsufficientStock(variant.id, variant.stock)
        variant.stock += delta
        return LedgerDraft(variant.id, delta, reason, None, actor_id, note)

    def is_low(self, stock: int, threshold: int) -> bool:
        """Low-stock warning (UC19.1, B1 6-2 "tồn ≤ 3"): sold out counts as low, unlike the
        "only n left" badge of `catalog.low_stock`."""
        return stock <= threshold
