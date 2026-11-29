"""OF-01: SetRule (BR20)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from ai_service.domain.outfit import SetRule, SetRuleViolation, VariantInfo


def item(slot: str, **changes) -> VariantInfo:
    values = {
        "variant_id": uuid4(),
        "product_id": uuid4(),
        "product_name": f"{slot} item",
        "slot": slot,
        "color": "Kem",
        "size": "M",
        "effective_price": 100_000,
        "in_stock": True,
        "published": True,
        "try_on_enabled": True,
        "tryon_image_url": "http://x/1.webp",
    }
    return VariantInfo(**{**values, **changes})


def test_of01_one_top_and_one_bottom_in_any_order() -> None:
    SetRule().validate([item("BOTTOM"), item("TOP")])


@pytest.mark.parametrize(
    "slots",
    [
        ["TOP"],
        ["TOP", "TOP"],
        ["BOTTOM", "BOTTOM"],
        ["ONE_PIECE", "BOTTOM"],  # a dress is never part of a set
        ["TOP", "ACCESSORY"],
        ["OTHER", "BOTTOM"],  # jackets are an outer layer (ADR 0003)
        ["TOP", "BOTTOM", "TOP"],
    ],
)
def test_of01_other_combinations_are_invalid(slots: list[str]) -> None:
    with pytest.raises(SetRuleViolation) as exc:
        SetRule().validate([item(s) for s in slots])
    assert exc.value.code == "INVALID_SET"


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"try_on_enabled": False}, "TRYON_NOT_AVAILABLE"),
        ({"published": False}, "TRYON_NOT_AVAILABLE"),
        ({"tryon_image_url": None}, "TRYON_NOT_AVAILABLE"),
        ({"in_stock": False}, "SET_UNAVAILABLE"),
    ],
)
def test_of01_each_item_must_be_available(changes, code) -> None:
    with pytest.raises(SetRuleViolation) as exc:
        SetRule().validate([item("TOP"), item("BOTTOM", **changes)])
    assert exc.value.code == code
