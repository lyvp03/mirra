"""WP-01..WP-06: the garment prompt the browser hands to Decart (domain.webcam, ADR 0023), and what
the self-hosted provider reads back from it (ADR 0040)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from ai_service.domain.outfit import BOTTOM, TOP, VariantInfo
from ai_service.domain.webcam import (
    GARMENT_KINDS,
    colour_words,
    garment_prompt,
    prompt_kinds,
    prompt_slots,
)

KEEP = "keep the person's face, body and background unchanged."


def item(slot: str, color: str) -> VariantInfo:
    return VariantInfo(
        variant_id=uuid4(),
        product_id=uuid4(),
        product_name="x",
        slot=slot,
        color=color,
        size="M",
        effective_price=100_000,
        in_stock=True,
        published=True,
        try_on_enabled=True,
        tryon_image_url="http://img/x.jpg",
    )


def test_wp01_one_item_follows_the_substitute_pattern() -> None:
    prompt = garment_prompt([item("TOP", "Trắng")])
    assert prompt == ("Substitute the current top with the white top shown in the image, " + KEEP)
    assert 20 <= len(prompt.split()) <= 30


def test_wp02_a_set_names_both_garments_top_first() -> None:
    prompt = garment_prompt([item("TOP", "Hồng"), item("BOTTOM", "Xanh navy")])
    assert prompt == (
        "Substitute the current top with the pink top and the current bottoms with the "
        "navy blue bottoms shown in the image, " + KEEP
    )
    assert 20 <= len(prompt.split()) <= 30


@pytest.mark.parametrize(
    ("slot", "color", "swap"),
    [
        ("ONE_PIECE", "Đen", "the current outfit with the black one-piece"),
        ("OTHER", "Be", "the current garment with the beige garment"),
        ("ACCESSORY", "Kem hoa nhí", "the current garment with the cream floral garment"),
    ],
)
def test_wp03_other_slots_and_colours(slot: str, color: str, swap: str) -> None:
    prompt = garment_prompt([item(slot, color)])
    assert prompt.startswith(f"Substitute {swap} shown in the image, ")
    assert 20 <= len(prompt.split()) <= 30


def test_wp04_unknown_colours_pass_through_and_no_items_is_an_error() -> None:
    assert colour_words("Xanh rêu") == "Xanh rêu"
    assert colour_words("  ĐEN ") == "black"
    with pytest.raises(ValueError):
        garment_prompt([])


def test_wp05_a_set_says_what_its_garments_are() -> None:
    white_top, yellow_shorts = item("TOP", "Trắng"), item("BOTTOM", "Vàng bơ")
    prompt = garment_prompt([white_top, yellow_shorts], ["off-the-shoulder top", "shorts"])
    assert prompt == (
        "Substitute the current top with the white off-the-shoulder top and the current bottoms "
        "with the butter yellow shorts shown in the image, " + KEEP
    )
    assert prompt_slots(prompt) == ["TOP", "BOTTOM"]
    with pytest.raises(ValueError):
        garment_prompt([white_top, yellow_shorts], ["off-the-shoulder top"])


@pytest.mark.parametrize("bottom", GARMENT_KINDS[BOTTOM])
@pytest.mark.parametrize("top", GARMENT_KINDS[TOP])
def test_wp06_prompt_kinds_reads_back_both_names(top: str, bottom: str) -> None:
    # "Xanh rêu" stays Vietnamese (wp04): the name still has to be found behind it.
    prompt = garment_prompt([item("TOP", "Xanh rêu"), item("BOTTOM", "Đen")], [top, bottom])
    assert prompt_kinds(prompt) == {"TOP": top, "BOTTOM": bottom}


def test_wp06_a_garment_without_a_name_is_left_out() -> None:
    pair = [item("TOP", "Trắng"), item("BOTTOM", "Đen")]
    assert prompt_kinds(garment_prompt(pair, [None, "shorts"])) == {"BOTTOM": "shorts"}
    assert prompt_kinds(garment_prompt(pair)) == {}
    assert prompt_kinds(garment_prompt([item("ONE_PIECE", "Đen")])) == {}
    assert prompt_kinds("") == {}


@pytest.mark.parametrize(
    ("slots", "expected"),
    [
        (["TOP"], ["TOP"]),
        (["BOTTOM"], ["BOTTOM"]),
        (["ONE_PIECE"], ["ONE_PIECE"]),
        (["TOP", "BOTTOM"], ["TOP", "BOTTOM"]),
        (["SCARF"], []),
    ],
)
def test_prompt_slots_reads_back_what_garment_prompt_wrote(slots, expected) -> None:
    assert prompt_slots(garment_prompt([item(slot, "Đen") for slot in slots])) == expected


def test_prompt_slots_of_other_text() -> None:
    assert prompt_slots("") == []
    assert prompt_slots("Put a hat on") == []
