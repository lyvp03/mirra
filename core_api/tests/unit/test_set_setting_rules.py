"""C10 D2, D13: the terms version setting and how `core-worker set-setting` reads a value."""

from __future__ import annotations

import pytest

from core_api.domain.settings import InvalidSetting, SettingSchemaRegistry
from core_api.workers.app import setting_value


def test_c10_the_terms_version_defaults_to_2026_12() -> None:
    assert SettingSchemaRegistry().defaults()["tryon.terms_version"] == "2026-12"


def test_c10_a_terms_version_has_at_most_20_characters() -> None:
    registry = SettingSchemaRegistry()

    assert registry.validate("tryon.terms_version", "x" * 20) == "x" * 20
    with pytest.raises(InvalidSetting):
        registry.validate("tryon.terms_version", "x" * 21)


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("2026-12", "2026-12"),
        ('"2026"', "2026"),
        ("2026", 2026),
        ("5", 5),
        ("2.5", 2.5),
        ("true", True),
        ('{"lat": 21, "lng": 105.8}', {"lat": 21, "lng": 105.8}),
        ("null", None),
        ("Hà Nội", "Hà Nội"),
    ],
)
def test_c10_a_value_is_json_when_it_parses_else_text(raw: str, value) -> None:
    assert setting_value(raw) == value
