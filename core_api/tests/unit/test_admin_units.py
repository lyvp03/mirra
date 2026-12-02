"""PAC-03 (unit part): the admin-unit CSV and its coordinate fallback (plan C4 section 4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from core_api.adapters.admin_units_csv import DEFAULT_ADMIN_UNITS, read_admin_units
from core_api.domain.admin_units import AdminUnitRow, AdminUnitsError, UnitLevel, resolve

HEADER = "level,code,province_code,name,lat,lng,coord_source\n"
# Test data with codes no real unit uses, for tests that need a few units.
TEST_ADMIN_UNITS = Path(__file__).resolve().parents[1] / "data" / "admin_units_test.csv"


def province(code: str, lat: float | None = 21.0, lng: float | None = 105.8) -> AdminUnitRow:
    return AdminUnitRow(UnitLevel.PROVINCE, code, None, f"Tỉnh {code}", lat, lng, "test")


def ward(code: str, of: str, lat: float | None = None, lng: float | None = None) -> AdminUnitRow:
    return AdminUnitRow(UnitLevel.WARD, code, of, f"Phường {code}", lat, lng, "test")


def test_pac03_a_ward_without_coordinates_takes_its_province_centre() -> None:
    units = resolve([province("99"), ward("99001", "99", 20.5, 105.1), ward("99002", "99")])

    assert [p.code for p in units.provinces] == ["99"]
    assert [(w.code, w.lat, w.lng) for w in units.wards] == [
        ("99001", 20.5, 105.1),
        ("99002", 21.0, 105.8),
    ]


def test_pac03_no_coordinate_for_the_ward_nor_its_province_stops_it() -> None:
    with pytest.raises(AdminUnitsError, match="99002"):
        resolve([province("99", None, None), ward("99001", "99", 20.5, 105.1), ward("99002", "99")])


def test_pac03_a_province_without_a_centre_is_fine_while_its_wards_have_theirs() -> None:
    units = resolve([province("99", None, None), ward("99001", "99", 20.5, 105.1)])

    assert [w.code for w in units.wards] == ["99001"]


@pytest.mark.parametrize(
    "rows",
    [
        [province("99"), province("99")],
        [province("99"), ward("99001", "99"), ward("99001", "99")],
        [province("99"), ward("98001", "98")],  # its province is not in the file
        [province("99", 21.0, None)],  # half a coordinate
        [province("99"), ward("99001", "99", None, 105.0)],
    ],
)
def test_pac03_inconsistent_files_are_refused(rows) -> None:
    with pytest.raises(AdminUnitsError):
        resolve(rows)


def write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "units.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_pac03_the_csv_is_read_with_empty_coordinates_as_none(tmp_path: Path) -> None:
    path = write(tmp_path, "province,99,,Tỉnh Thử,21.0,105.8,test\nward,99001,99,Phường A,,,\n")

    rows = read_admin_units(path)

    assert rows == [
        AdminUnitRow(UnitLevel.PROVINCE, "99", None, "Tỉnh Thử", 21.0, 105.8, "test"),
        AdminUnitRow(UnitLevel.WARD, "99001", "99", "Phường A", None, None, ""),
    ]


@pytest.mark.parametrize(
    "body",
    [
        "county,99,,X,1,1,test\n",  # unknown level
        "province,123456,,X,1,1,test\n",  # province code longer than 5
        "ward,12345678901,99,X,1,1,test\n",  # ward code longer than 10
        "province,99,,,1,1,test\n",  # no name
        f"province,99,,{'x' * 101},1,1,test\n",
        "province,99,,X,north,1,test\n",
        "province,99,,X,91,1,test\n",  # latitude out of range
        "ward,99001,,X,1,1,test\n",  # a ward needs its province
        "province,99,98,X,1,1,test\n",  # a province has none
        "province,99,,X,1,1\n",  # a column missing
    ],
)
def test_pac03_bad_rows_name_their_line(tmp_path: Path, body: str) -> None:
    with pytest.raises(AdminUnitsError, match="line 2"):
        read_admin_units(write(tmp_path, body))


def test_pac03_a_wrong_header_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "units.csv"
    path.write_text("code,name\n99,X\n", encoding="utf-8")

    with pytest.raises(AdminUnitsError, match="header"):
        read_admin_units(path)


def test_pac03_the_test_file_uses_codes_no_real_unit_has() -> None:
    units = resolve(read_admin_units(TEST_ADMIN_UNITS))
    real = resolve(read_admin_units(DEFAULT_ADMIN_UNITS))

    assert units.provinces and units.wards
    assert not {p.code for p in units.provinces} & {p.code for p in real.provinces}
    assert not {w.code for w in units.wards} & {w.code for w in real.wards}


def test_pac03_the_shipped_file_has_every_unit_of_the_2025_reform() -> None:
    """ADR 0022: 34 provinces and 3,321 wards, unique codes, each ward in a province, and every
    point inside Vietnam."""
    rows = read_admin_units(DEFAULT_ADMIN_UNITS)
    units = resolve(rows)  # refuses duplicates, orphans and missing coordinates

    provinces = {p.code for p in units.provinces}
    assert (len(units.provinces), len(units.wards)) == (34, 3321)
    assert len(provinces) == 34 and len({w.code for w in units.wards}) == 3321
    assert all(w.province_code in provinces for w in units.wards)
    assert all(
        row.lat is not None and row.lng is not None for row in rows
    )  # none needs the fallback
    assert all(8 <= w.lat <= 23.5 and 102 <= w.lng <= 115 for w in units.wards)
    assert all(
        8 <= row.lat <= 23.5 and 102 <= row.lng <= 115
        for row in rows
        if row.lat is not None and row.lng is not None
    )
    assert all(len(p.code) == 2 for p in units.provinces)
    assert all(len(w.code) == 5 for w in units.wards)
