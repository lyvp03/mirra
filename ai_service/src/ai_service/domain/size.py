"""SizeAdvisor (B6 4-1 <<domain>>): compares body measurements with a size chart in code.

Rules (docs/plans/read-tools.md 2.1): a value inside a row picks that row; between two rows the
larger one; up to `TOLERANCE` outside the table the end row; further out no size. Girths decide
when given (the largest, so nothing is tight), else weight; height is reported, never decisive.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

TOLERANCE = 5  # cm or kg beyond the first / last row
GIRTHS = ("bust", "waist", "hip")
LABELS = {
    "bust": ("Vòng ngực", "cm"),
    "waist": ("Vòng eo", "cm"),
    "hip": ("Vòng hông", "cm"),
    "weight_kg": ("Cân nặng", "kg"),
    "height": ("Chiều cao", "cm"),
}


@dataclass(frozen=True)
class SizeChart:
    """`size_charts.measurements` (B4): rows ordered small to large, ranges as "82-85"."""

    measures: tuple[str, ...]
    rows: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class Measurements:
    height: float
    weight_kg: float
    bust: float | None = None
    waist: float | None = None
    hip: float | None = None


@dataclass(frozen=True)
class SizeAdvice:
    size: str | None  # None: outside the chart
    reasons: tuple[str, ...]  # one Vietnamese line per measurement used


class SizeAdvisor:
    def recommend(self, chart: SizeChart, m: Measurements) -> SizeAdvice:
        matches: dict[str, int | None] = {}
        for field in fields(m):
            value = getattr(m, field.name)
            if value is not None and field.name in chart.rows[0]:
                matches[field.name] = _row_for(chart, field.name, value)
        reasons = tuple(_reason(chart, name, getattr(m, name), i) for name, i in matches.items())
        decisive = [n for n in GIRTHS if n in matches] or ["weight_kg"]
        picked = [matches.get(name) for name in decisive]
        if not picked or any(i is None for i in picked):
            return SizeAdvice(None, reasons)
        return SizeAdvice(chart.rows[max(i for i in picked if i is not None)]["size"], reasons)


def _bounds(value: str) -> tuple[float, float]:
    low, _, high = value.partition("-")
    return float(low), float(high or low)


def _row_for(chart: SizeChart, measure: str, value: float) -> int | None:
    first_low = _bounds(chart.rows[0][measure])[0]
    last_high = _bounds(chart.rows[-1][measure])[1]
    if not first_low - TOLERANCE <= value <= last_high + TOLERANCE:
        return None
    for index, row in enumerate(chart.rows):
        if value <= _bounds(row[measure])[1]:
            return index
    return len(chart.rows) - 1


def _reason(chart: SizeChart, measure: str, value: float, index: int | None) -> str:
    label, unit = LABELS[measure]
    fits = "ngoài bảng size" if index is None else f"hợp size {chart.rows[index]['size']}"
    return f"{label} {value:g}{unit}: {fits}"
