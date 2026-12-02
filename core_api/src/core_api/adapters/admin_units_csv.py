"""Reads the admin-unit CSV (plan C4 section 4): UTF-8, one row per province or ward, columns
`level, code, province_code, name, lat, lng, coord_source`. Every row is checked before anything
is stored; an error names its line.

The shipped file holds the 34 provinces and 3,321 wards in force since the 2025 reform, with centre
coordinates (ADR 0022); its sources and attribution are in `data/README.md` next to it.
"""

from __future__ import annotations

import csv
import math
import unicodedata
from pathlib import Path

from core_api.domain.admin_units import (
    NAME_LENGTH,
    PROVINCE_CODE_LENGTH,
    WARD_CODE_LENGTH,
    AdminUnitRow,
    AdminUnitsError,
    UnitLevel,
)

DEFAULT_ADMIN_UNITS = Path(__file__).resolve().parents[1] / "data" / "admin_units.csv"
COLUMNS = ["level", "code", "province_code", "name", "lat", "lng", "coord_source"]


def read_admin_units(path: Path) -> list[AdminUnitRow]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        if next(reader, None) != COLUMNS:
            raise AdminUnitsError(f"{path.name}: the header must be {','.join(COLUMNS)}")
        rows = []
        for line, values in enumerate(reader, start=2):
            if not values:
                continue
            try:
                rows.append(_row(values))
            except (AdminUnitsError, ValueError) as exc:
                raise AdminUnitsError(f"{path.name} line {line}: {exc}") from exc
    return rows


def _row(values: list[str]) -> AdminUnitRow:
    if len(values) != len(COLUMNS):
        raise AdminUnitsError(f"expected {len(COLUMNS)} columns, found {len(values)}")
    level, code, province_code, name, lat, lng, source = (v.strip() for v in values)
    unit = UnitLevel(level)
    is_ward = unit is UnitLevel.WARD
    _code(code, WARD_CODE_LENGTH if is_ward else PROVINCE_CODE_LENGTH)
    if is_ward:
        _code(province_code, PROVINCE_CODE_LENGTH)
    elif province_code:
        raise AdminUnitsError("a province belongs to no province")
    name = unicodedata.normalize("NFC", name)  # as the web sends text
    if not 1 <= len(name) <= NAME_LENGTH:
        raise AdminUnitsError(f"the name must have 1 to {NAME_LENGTH} characters")
    return AdminUnitRow(
        unit,
        code,
        province_code or None,
        name,
        _degrees(lat, 90),
        _degrees(lng, 180),
        source,
    )


def _code(code: str, length: int) -> None:
    if not (code.isascii() and code.isdigit() and len(code) <= length):
        raise AdminUnitsError(f"code {code!r} must be at most {length} digits")


def _degrees(value: str, limit: float) -> float | None:
    if not value:
        return None
    number = float(value)
    if not (math.isfinite(number) and -limit <= number <= limit):
        raise AdminUnitsError(f"coordinate {value} is out of range")
    return number
