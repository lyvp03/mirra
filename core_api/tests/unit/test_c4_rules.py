"""PAC-02: the address book and the cart rules (UC04.2, UC04.3, UC06; plan C4 rules 1, 4, 5)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from core_api.domain.addresses import MAX_ADDRESSES, AddressBook, DefaultChange
from core_api.domain.cart import MAX_QUANTITY, CartLine, CartRules

T0 = datetime(2026, 12, 2, tzinfo=UTC)
A, B, C = (uuid.UUID(int=n) for n in (1, 2, 3))

# --------------------------------------------------------------------------- address book


def test_pac02_five_addresses_at_most() -> None:
    book = AddressBook()

    assert MAX_ADDRESSES == 5
    assert book.can_add(4) and not book.can_add(5) and not book.can_add(6)


@pytest.mark.parametrize(
    ("count", "wanted", "expected"),
    [(0, False, True), (0, True, True), (2, False, False), (2, True, True)],
)
def test_pac02_the_first_address_is_the_default(count: int, wanted: bool, expected: bool) -> None:
    assert AddressBook().default_on_add(count, wanted) is expected


@pytest.mark.parametrize(
    ("is_default", "wanted", "expected"),
    [
        (False, True, DefaultChange.MAKE_DEFAULT),
        (True, True, DefaultChange.NONE),
        (False, False, DefaultChange.NONE),
        (False, None, DefaultChange.NONE),
        (True, None, DefaultChange.NONE),
        (True, False, DefaultChange.REFUSED),  # UC04.3: exactly one default
    ],
)
def test_pac02_changing_the_default(is_default: bool, wanted, expected: DefaultChange) -> None:
    assert AddressBook().default_change(is_default, wanted) is expected


def test_pac02_the_newest_remaining_address_takes_over_the_default() -> None:
    remaining = [(A, T0), (B, T0 + timedelta(days=2)), (C, T0 + timedelta(days=1))]

    assert AddressBook().next_default(remaining) == B
    assert AddressBook().next_default([]) is None


def test_pac02_equal_times_still_give_one_answer() -> None:
    assert AddressBook().next_default([(B, T0), (A, T0)]) == AddressBook().next_default(
        [(A, T0), (B, T0)]
    )


# --------------------------------------------------------------------------- cart


@pytest.mark.parametrize(("quantity", "valid"), [(0, False), (1, True), (10, True), (11, False)])
def test_pac02_a_line_holds_one_to_ten(quantity: int, valid: bool) -> None:
    assert MAX_QUANTITY == 10
    assert CartRules().is_valid_quantity(quantity) is valid


@pytest.mark.parametrize(
    ("old", "new", "stock", "refused"),
    [
        (0, 1, 0, True),  # UC06 1a: nothing is added from an empty stock
        (0, 2, 2, False),
        (0, 3, 2, True),
        (1, 3, 2, True),  # raising beyond the stock
        (5, 3, 1, False),  # lowering is always allowed (rule 4)
        (3, 3, 1, False),  # unchanged
        (2, 3, 3, False),
    ],
)
def test_pac02_only_raising_beyond_the_stock_is_refused(
    old: int, new: int, stock: int, refused: bool
) -> None:
    assert CartRules().beyond_stock(old, new, stock) is refused


def test_pac02_merge_sums_duplicates_and_existing_lines_capped_at_ten() -> None:
    lines = [CartLine(A, 3), CartLine(B, 9), CartLine(A, 4), CartLine(B, 5), CartLine(C, 1)]

    merged = CartRules().merged({A: 2, B: 1}, lines)

    assert merged == {A: 9, B: 10, C: 1}


def test_pac02_merge_keeps_the_order_of_first_appearance() -> None:
    lines = [CartLine(C, 1), CartLine(A, 1), CartLine(C, 1)]

    assert list(CartRules().merged({}, lines)) == [C, A]


@pytest.mark.parametrize(("old", "extra", "result"), [(0, 4, 4), (7, 4, 10), (10, 1, 10)])
def test_pac02_increase_is_capped(old: int, extra: int, result: int) -> None:
    assert CartRules().increased(old, extra) == result
