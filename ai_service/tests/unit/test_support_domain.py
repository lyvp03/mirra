"""SC-01, SC-02 (plan `support-code`, ADR 0046): the support code and the facts, no database."""

from __future__ import annotations

import importlib.util
import re
import string
from pathlib import Path
from typing import Any

import pytest

from ai_service.domain.support import (
    ALPHABET,
    CODE_PATTERN,
    LENGTH,
    MAX_ORDER_CODES,
    MAX_PRODUCTS,
    ActionRecord,
    CartActionFact,
    InvalidSupportCode,
    MessageRecord,
    OutfitFact,
    OutfitItemFact,
    ProductFact,
    build_facts,
    display,
    new_code,
    normalise,
)

# --------------------------------------------------------------------------- SC-01 the code


def test_sc01_the_alphabet_is_crockford_base32_without_confusable_letters() -> None:
    assert len(ALPHABET) == 32 == len(set(ALPHABET))
    assert set(ALPHABET) == set(string.digits + string.ascii_uppercase) - set("ILOU")


def test_sc01_the_database_check_accepts_exactly_the_alphabet() -> None:
    """The CHECK of ai.conversations.support_code and the domain must agree, or a code the
    service makes would fail on insert."""
    for char in string.digits + string.ascii_uppercase:
        assert bool(re.fullmatch(CODE_PATTERN, char * LENGTH)) is (char in ALPHABET), char


def test_sc01_migration_0009_checks_the_same_pattern() -> None:
    """The migration keeps its own copy of the pattern (it must not follow later code); a
    difference would let the model and the database disagree."""
    path = Path(__file__).parents[2] / "migrations/versions/0009_add_conversation_support_code.py"
    spec = importlib.util.spec_from_file_location("migration_0009", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration._CODE_PATTERN == CODE_PATTERN


def test_sc01_a_new_code_has_8_characters_of_the_alphabet() -> None:
    for _ in range(200):
        code = new_code()
        assert re.fullmatch(CODE_PATTERN, code)


def test_sc01_a_new_code_uses_every_position_of_the_alphabet() -> None:
    picks = iter(range(32))
    assert new_code(lambda n: next(picks)) == ALPHABET[:LENGTH]


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("ABCD2345", "ABCD2345"),
        ("ABCD-2345", "ABCD2345"),
        ("abcd-2345", "ABCD2345"),
        ("  abcd 2345 ", "ABCD2345"),
        ("AB-CD-23-45", "ABCD2345"),
    ],
)
def test_sc01_what_staff_type_is_normalised(typed: str, stored: str) -> None:
    assert normalise(typed) == stored


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "ABCD234",
        "ABCD23456",
        "ABCD-234I",
        "ABCD-234L",
        "ABCD-234O",
        "ABCD-234U",
        "ABCD_2345",
        "ÂBCD2345",
        "ABCD/2345",
    ],
)
def test_sc01_a_malformed_code_is_refused(typed: str) -> None:
    with pytest.raises(InvalidSupportCode):
        normalise(typed)


def test_sc01_a_code_is_shown_in_two_groups_of_four() -> None:
    assert display("ABCD2345") == "ABCD-2345"
    assert normalise(display("ABCD2345")) == "ABCD2345"


# --------------------------------------------------------------------------- SC-02 the facts


def _products_card(*items: tuple[str, str]) -> dict[str, Any]:
    return {
        "type": "products",
        "items": [
            {"slug": slug, "name": name, "price": 1, "in_stock": True} for slug, name in items
        ],
    }


def _outfit_card(*sets: list[tuple[str, str, str]]) -> dict[str, Any]:
    return {
        "type": "outfit",
        "outfit_id": "x",
        "sets": [
            {
                "index": n,
                "reason": "",
                "items": [{"product_slug": s, "name": nm, "color": c} for s, nm, c in items],
            }
            for n, items in enumerate(sets)
        ],
    }


def _user(text: str) -> MessageRecord:
    return MessageRecord(role="USER", content=text, cards=None)


def _assistant(text: str, *cards: dict[str, Any]) -> MessageRecord:
    return MessageRecord(role="ASSISTANT", content=text, cards=list(cards) or None)


def test_sc02_an_empty_conversation_has_no_facts() -> None:
    facts = build_facts([], [])
    assert (facts.products, facts.outfits, facts.cart_actions, facts.order_codes) == ((),) * 4


def test_sc02_products_and_sets_come_from_the_cards_in_order_without_repeats() -> None:
    messages = [
        _user("váy đi tiệc"),
        _assistant("", _products_card(("lily-dress", "Lily Dress"), ("rose-skirt", "Rose Skirt"))),
        _assistant("", _products_card(("lily-dress", "Lily Dress"))),
        _assistant(
            "",
            _outfit_card(
                [("ivy-top", "Ivy Top", "Kem"), ("rose-skirt", "Rose Skirt", "Đen")],
                [("ivy-top", "Ivy Top", "Kem"), ("rose-skirt", "Rose Skirt", "Đen")],  # repeat
            ),
        ),
    ]
    facts = build_facts(messages, [])
    assert facts.products == (
        ProductFact("lily-dress", "Lily Dress"),
        ProductFact("rose-skirt", "Rose Skirt"),
    )
    assert facts.outfits == (
        OutfitFact(
            (
                OutfitItemFact("ivy-top", "Ivy Top", "Kem"),
                OutfitItemFact("rose-skirt", "Rose Skirt", "Đen"),
            )
        ),
    )


def test_sc02_only_the_newest_products_are_kept() -> None:
    card = _products_card(*((f"p-{n}", f"P {n}") for n in range(MAX_PRODUCTS + 5)))
    facts = build_facts([_assistant("", card)], [])
    assert len(facts.products) == MAX_PRODUCTS
    assert facts.products[-1].slug == f"p-{MAX_PRODUCTS + 4}"


def test_sc02_cart_actions_keep_their_decision_and_take_the_name_from_a_card() -> None:
    messages = [_assistant("", _products_card(("lily-dress", "Lily Dress")))]
    actions = [
        ActionRecord(
            "add_to_cart",
            {"slug": "lily-dress", "color": "Kem", "size": "M", "quantity": 2},
            "CONFIRMED",
        ),
        ActionRecord("add_to_cart", {"slug": "unseen", "color": "Đỏ", "size": "S"}, "REJECTED"),
        ActionRecord(
            "update_order_status", {"order_code": "2611030001", "action": "ship"}, "CONFIRMED"
        ),
    ]
    assert build_facts(messages, actions).cart_actions == (
        CartActionFact("lily-dress", "Lily Dress", "Kem", "M", 2, "CONFIRMED"),
        CartActionFact("unseen", None, "Đỏ", "S", 1, "REJECTED"),  # quantity defaults to 1
    )


@pytest.mark.parametrize(
    "card",
    [
        {"type": "products"},
        {"type": "products", "items": [{"slug": "x"}]},  # no name
        {"type": "outfit", "sets": [{"items": [{"product_slug": "x", "name": "X"}]}]},  # no color
        {"type": "orders", "items": [{"code": "2611030001"}]},  # a Staff card: not a fact here
        {"no_type": True},
    ],
)
def test_sc02_a_card_missing_fields_is_skipped_not_an_error(card: dict[str, Any]) -> None:
    facts = build_facts([_assistant("", card)], [])
    assert facts.products == () and facts.outfits == ()


def test_sc02_a_cart_action_missing_fields_is_skipped() -> None:
    actions = [ActionRecord("add_to_cart", {"slug": "x", "color": "Kem"}, "PENDING")]
    assert build_facts([], actions).cart_actions == ()


def test_sc02_order_codes_are_10_digit_numbers_of_both_sides_in_order() -> None:
    messages = [
        _user("đơn 2611030002 của mình giao sai, mã cũ 2611030001"),
        _assistant("Đơn 2611030002 đang giao."),
        _user("tài khoản 12611030003, mã 261103000"),  # 11 and 9 digits
    ]
    assert build_facts(messages, []).order_codes == ("2611030002", "2611030001")


@pytest.mark.parametrize(
    "text",
    [
        "gọi mình 0912345678 nhé",  # a phone number: 10 digits starting with 0
        "0901120001",  # even one that reads as a date
        "2613010001",  # month 13
        "2611320001",  # day 32
        "2611000001",  # day 00
    ],
)
def test_sc02_a_phone_number_or_impossible_date_is_not_an_order_code(text: str) -> None:
    """Core's codes are YYMMDD + 4 digits; Staff must not be sent to look up a phone number."""
    assert build_facts([_user(text)], []).order_codes == ()


def test_sc02_order_codes_are_capped() -> None:
    text = " ".join(f"26110300{n:02d}" for n in range(MAX_ORDER_CODES + 3))
    assert len(build_facts([_user(text)], []).order_codes) == MAX_ORDER_CODES
