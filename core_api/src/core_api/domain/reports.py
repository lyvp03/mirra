"""Report rules (B1 UC26; plan C9 rule 6, D16-D18): the period in Vietnam days, the try-on to
purchase rate and the CSV file."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

VIETNAM = timezone(timedelta(hours=7))
MAX_DAYS = 366
TOP_PRODUCTS = 10
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
BOM = "﻿"


class InvalidPeriod(ValueError):
    pass


@dataclass(frozen=True)
class ReportPeriod:
    """`start` to `end`, both included, 1 to 366 Vietnam days (D16)."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise InvalidPeriod("from must not be after to")
        if (self.end - self.start).days + 1 > MAX_DAYS:
            raise InvalidPeriod(f"a report covers at most {MAX_DAYS} days")

    @property
    def first_instant(self) -> datetime:
        return datetime.combine(self.start, time(), VIETNAM)

    @property
    def after_instant(self) -> datetime:
        """The first instant after the period."""
        return datetime.combine(self.end, time(), VIETNAM) + timedelta(days=1)

    def days(self) -> list[date]:
        return [self.start + timedelta(days=n) for n in range((self.end - self.start).days + 1)]


@dataclass(frozen=True)
class TryOnPair:
    """What ai_service reports of one customer's try-on: the variants worn together and the
    first time (D17)."""

    user_id: UUID
    variant_ids: tuple[UUID, ...]
    first_at: datetime


@dataclass(frozen=True)
class Purchase:
    """One line of a customer's order that counts as bought (not cancelled)."""

    user_id: UUID
    variant_id: UUID
    ordered_at: datetime


@dataclass(frozen=True)
class Conversion:
    tried: int
    bought: int
    rate: float | None  # None when nothing was tried


def tryon_conversion(pairs: Sequence[TryOnPair], purchases: Iterable[Purchase]) -> Conversion:
    """A try-on counts as bought when its customer ordered one of its variants at or after the
    first try (D17)."""
    by_user: dict[UUID, list[Purchase]] = {}
    for purchase in purchases:
        by_user.setdefault(purchase.user_id, []).append(purchase)
    bought = sum(
        1
        for pair in pairs
        if any(
            p.variant_id in pair.variant_ids and p.ordered_at >= pair.first_at
            for p in by_user.get(pair.user_id, ())
        )
    )
    tried = len(pairs)
    return Conversion(tried, bought, round(bought / tried, 4) if tried else None)


def average_order_value(revenue: int, delivered: int) -> int | None:
    """Whole VND; None without delivered orders."""
    return round(revenue / delivered) if delivered else None


def csv_cell(value: Any) -> str:
    """Text a spreadsheet would run as a formula starts with a quote (D18); numbers stay."""
    if value is None:
        return ""
    text = str(value)
    if isinstance(value, str) and text.startswith(_FORMULA_START):
        return "'" + text
    return text


@dataclass(frozen=True)
class CsvSection:
    title: str
    header: Sequence[str]
    rows: Sequence[Sequence[Any]]


def build_csv(sections: Sequence[CsvSection]) -> bytes:
    """UTF-8 with a BOM, so spreadsheet programs read Vietnamese; sections one after the other,
    each with its title, header and rows, a blank line between them (D18)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    for n, section in enumerate(sections):
        if n:
            writer.writerow([])
        writer.writerow([csv_cell(section.title)])
        writer.writerow([csv_cell(cell) for cell in section.header])
        for row in section.rows:
            writer.writerow([csv_cell(cell) for cell in row])
    return (BOM + out.getvalue()).encode("utf-8")
