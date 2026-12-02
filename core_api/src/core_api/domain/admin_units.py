"""Provinces and wards (B4 provinces, wards; plan C4 section 4).

The seed file has one row per unit. Province rows carry the province centre, which B4 keeps in no
table: it only fills in a ward that has no coordinate of its own (B1 6.3), so `wards.lat` and
`wards.lng` always have a value.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

PROVINCE_CODE_LENGTH = 5  # B4 provinces.code varchar(5)
WARD_CODE_LENGTH = 10  # B4 wards.code varchar(10)
NAME_LENGTH = 100


class AdminUnitsError(ValueError):
    pass


class UnitLevel(StrEnum):
    PROVINCE = "province"
    WARD = "ward"


@dataclass(frozen=True)
class AdminUnitRow:
    """One row of the seed file."""

    level: UnitLevel
    code: str
    province_code: str | None  # wards only
    name: str
    lat: float | None
    lng: float | None
    coord_source: str  # where the coordinate came from; not stored


@dataclass(frozen=True)
class ProvinceRecord:
    code: str
    name: str


@dataclass(frozen=True)
class WardRecord:
    code: str
    province_code: str
    name: str
    lat: float
    lng: float


@dataclass(frozen=True)
class AdminUnits:
    provinces: list[ProvinceRecord]
    wards: list[WardRecord]


def resolve(rows: Iterable[AdminUnitRow]) -> AdminUnits:
    """Checks the file as a whole and fills in missing ward coordinates from the province."""
    rows = list(rows)
    centres: dict[str, tuple[float, float] | None] = {}
    provinces: list[ProvinceRecord] = []
    for row in rows:
        if row.level is UnitLevel.PROVINCE:
            if row.code in centres:
                raise AdminUnitsError(f"Province {row.code} appears twice")
            centres[row.code] = _point(row)
            provinces.append(ProvinceRecord(row.code, row.name))
    wards: list[WardRecord] = []
    seen: set[str] = set()
    for row in rows:
        if row.level is not UnitLevel.WARD:
            continue
        if row.code in seen:
            raise AdminUnitsError(f"Ward {row.code} appears twice")
        seen.add(row.code)
        if row.province_code not in centres:
            raise AdminUnitsError(f"Ward {row.code}: no province {row.province_code} in the file")
        point = _point(row) or centres[row.province_code]
        if point is None:
            raise AdminUnitsError(f"Ward {row.code} has no coordinate and its province none either")
        wards.append(WardRecord(row.code, row.province_code, row.name, *point))
    return AdminUnits(provinces, wards)


def _point(row: AdminUnitRow) -> tuple[float, float] | None:
    if row.lat is None and row.lng is None:
        return None
    if row.lat is None or row.lng is None:
        raise AdminUnitsError(f"{row.level} {row.code} has half a coordinate")
    return row.lat, row.lng
