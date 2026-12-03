"""ORD-04: StockPolicy (take, give_back, adjust, is_low), OrderCodeGenerator (B5 8-2, plan C5
rule 7) and OrderAccessPolicy (BR12, plan C5 rule 6), every branch."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pytest

from core_api.domain.cart import CartLine
from core_api.domain.inventory import InsufficientStock, LedgerDraft, LedgerReason, StockPolicy
from core_api.domain.orders import (
    OrderAccess,
    OrderAccessDenied,
    OrderAccessPolicy,
    OrderCodeGenerator,
    token_hash,
)
from core_api.domain.roles import Role

A, B, C = (uuid.UUID(int=n) for n in (1, 2, 3))
ORDER, LAN, MAI = (uuid.UUID(int=n) for n in (10, 11, 12))
NOW = datetime(2026, 12, 3, 8, 0, tzinfo=UTC)
TOKEN = "guest-token-of-32-bytes-in-url-safe-base64"


@dataclass
class Variant:  # a locked row of `product_variants`
    id: uuid.UUID
    stock: int


# --------------------------------------------------------------------------- StockPolicy.take


def test_ord04_take_exactly_the_stock_leaves_zero_and_drafts_one_row_per_variant() -> None:
    rows = [Variant(A, 2), Variant(B, 5)]

    drafts = StockPolicy().take(
        rows, [CartLine(A, 2), CartLine(B, 3)], order_id=ORDER, actor_id=LAN
    )

    assert [v.stock for v in rows] == [0, 2]
    assert drafts == [
        LedgerDraft(A, -2, LedgerReason.ORDER_PLACED, ORDER, LAN),
        LedgerDraft(B, -3, LedgerReason.ORDER_PLACED, ORDER, LAN),
    ]


def test_ord04_take_refuses_the_first_short_line_and_touches_nothing() -> None:
    rows = [Variant(A, 5), Variant(B, 1), Variant(C, 0)]

    with pytest.raises(InsufficientStock) as short:
        StockPolicy().take(rows, [CartLine(A, 1), CartLine(B, 2), CartLine(C, 1)])

    assert (short.value.variant_id, short.value.available) == (B, 1)
    assert [v.stock for v in rows] == [5, 1, 0]


def test_ord04_take_sums_two_lines_of_one_variant() -> None:
    rows = [Variant(A, 5)]

    drafts = StockPolicy().take(rows, [CartLine(A, 2), CartLine(A, 3)])

    assert rows[0].stock == 0
    assert drafts == [LedgerDraft(A, -5, LedgerReason.ORDER_PLACED)]

    with pytest.raises(InsufficientStock) as short:
        StockPolicy().take([Variant(A, 5)], [CartLine(A, 3), CartLine(A, 3)])
    assert short.value.available == 5


def test_ord04_a_guest_order_has_no_actor() -> None:
    [draft] = StockPolicy().take([Variant(A, 1)], [CartLine(A, 1)], order_id=ORDER)

    assert (draft.order_id, draft.actor_id) == (ORDER, None)


def test_ord04_take_needs_every_variant_locked() -> None:
    with pytest.raises(ValueError, match="not locked"):
        StockPolicy().take([Variant(A, 1)], [CartLine(B, 1)])


def test_ord04_an_empty_line_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="at least one"):
        StockPolicy().take([Variant(A, 1)], [CartLine(A, 0)])


# --------------------------------------------------------------------------- give_back, adjust


@dataclass(frozen=True)
class Item:  # a row of `order_items`
    variant_id: uuid.UUID
    quantity: int


@pytest.mark.parametrize("reason", [LedgerReason.ORDER_CANCELLED, LedgerReason.RETURNED])
def test_ord04_give_back_adds_the_lines_and_drafts_positive_rows(reason: LedgerReason) -> None:
    rows = [Variant(A, 0), Variant(B, 7)]

    drafts = StockPolicy().give_back(rows, [Item(A, 2), Item(B, 1)], reason, order_id=ORDER)

    assert [v.stock for v in rows] == [2, 8]
    assert drafts == [LedgerDraft(A, 2, reason, ORDER), LedgerDraft(B, 1, reason, ORDER)]


@pytest.mark.parametrize(
    "reason", [LedgerReason.ORDER_PLACED, LedgerReason.RECEIVE, LedgerReason.ADJUST]
)
def test_ord04_only_a_cancel_or_a_return_gives_stock_back(reason: LedgerReason) -> None:
    with pytest.raises(ValueError):
        StockPolicy().give_back([Variant(A, 0)], [Item(A, 1)], reason)


def test_ord04_adjust_moves_the_stock_and_keeps_the_note() -> None:
    variant = Variant(A, 3)

    draft = StockPolicy().adjust(variant, -2, actor_id=MAI, note="hỏng")
    received = StockPolicy().adjust(variant, 10, reason=LedgerReason.RECEIVE, actor_id=MAI)

    assert variant.stock == 11
    assert draft == LedgerDraft(A, -2, LedgerReason.ADJUST, None, MAI, "hỏng")
    assert received == LedgerDraft(A, 10, LedgerReason.RECEIVE, None, MAI, None)


def test_ord04_adjust_never_goes_below_zero_and_never_by_nothing() -> None:
    variant = Variant(A, 3)

    with pytest.raises(InsufficientStock) as short:
        StockPolicy().adjust(variant, -4)
    assert short.value.available == 3
    with pytest.raises(ValueError):
        StockPolicy().adjust(variant, 0)
    with pytest.raises(ValueError):
        StockPolicy().adjust(variant, 1, reason=LedgerReason.ORDER_PLACED)
    assert variant.stock == 3


@pytest.mark.parametrize(("stock", "low"), [(0, True), (3, True), (4, False)])
def test_ord04_low_stock_is_at_or_below_the_threshold(stock: int, low: bool) -> None:
    assert StockPolicy().is_low(stock, 3) is low


# --------------------------------------------------------------------------- order code


def test_ord04_an_order_code_is_ten_digits_day_then_sequence() -> None:
    code = OrderCodeGenerator().next(date(2026, 12, 3), 2)

    assert code == "2612030002"
    assert len(code) == 10 and code.isdigit()
    assert code.startswith("261203")


@pytest.mark.parametrize(
    ("sequence", "suffix"), [(0, "0000"), (9999, "9999"), (10_000, "0000"), (12_345, "2345")]
)
def test_ord04_the_sequence_wraps_at_ten_thousand(sequence: int, suffix: str) -> None:
    assert OrderCodeGenerator().next(date(2026, 1, 1), sequence) == "260101" + suffix


def test_ord04_a_negative_sequence_is_a_programming_error() -> None:
    with pytest.raises(ValueError):
        OrderCodeGenerator().next(date(2026, 1, 1), -1)


def test_ord04_the_day_is_the_vietnam_day() -> None:
    assert OrderCodeGenerator.day_of(datetime(2026, 12, 3, 16, 59, tzinfo=UTC)) == date(2026, 12, 3)
    assert OrderCodeGenerator.day_of(datetime(2026, 12, 3, 17, 0, tzinfo=UTC)) == date(2026, 12, 4)
    with pytest.raises(ValueError):
        OrderCodeGenerator.day_of(datetime(2026, 12, 3, 17, 0))


# --------------------------------------------------------------------------- access


@dataclass(frozen=True)
class Owned:  # the columns of `orders` the policy reads
    user_id: uuid.UUID | None
    guest_token_hash: str | None


CUSTOMER_ORDER = Owned(LAN, None)
GUEST_ORDER = Owned(None, token_hash(TOKEN))
CUSTOMER = OrderAccess(LAN, Role.CUSTOMER)
GUEST = OrderAccess(token=TOKEN)


def check(order: Owned, access: OrderAccess, closed_at: datetime | None = None, now=NOW) -> None:
    OrderAccessPolicy().check(order, access, closed_at, now, link_days=7)


def refused(order: Owned, access: OrderAccess, closed_at=None, now=NOW) -> str:
    with pytest.raises(OrderAccessDenied) as denied:
        check(order, access, closed_at, now)
    return denied.value.code


def test_ord04_the_owner_reads_the_order_whatever_its_age() -> None:
    check(CUSTOMER_ORDER, CUSTOMER)
    check(CUSTOMER_ORDER, CUSTOMER, closed_at=NOW - timedelta(days=400))


def test_ord04_another_customer_sees_not_found() -> None:
    assert refused(CUSTOMER_ORDER, OrderAccess(MAI, Role.CUSTOMER)) == "NOT_FOUND"
    assert refused(GUEST_ORDER, CUSTOMER) == "NOT_FOUND"


@pytest.mark.parametrize("role", [Role.STAFF, Role.ADMIN])
def test_ord04_staff_and_admin_are_forbidden_on_customer_routes(role: Role) -> None:
    assert refused(CUSTOMER_ORDER, OrderAccess(MAI, role)) == "FORBIDDEN"
    assert refused(CUSTOMER_ORDER, OrderAccess(LAN, role)) == "FORBIDDEN"


def test_ord04_a_signed_in_user_is_judged_by_ownership_not_by_a_token() -> None:
    # B6 3-3: a Customer must be the owner; the token is the guest's way in.
    assert refused(GUEST_ORDER, OrderAccess(LAN, Role.CUSTOMER, TOKEN)) == "NOT_FOUND"


def test_ord04_no_user_and_no_token_is_unauthenticated() -> None:
    assert refused(GUEST_ORDER, OrderAccess()) == "UNAUTHENTICATED"
    assert refused(CUSTOMER_ORDER, OrderAccess()) == "UNAUTHENTICATED"


def test_ord04_the_right_token_opens_a_guest_order() -> None:
    check(GUEST_ORDER, GUEST)
    check(GUEST_ORDER, GUEST, closed_at=NOW - timedelta(days=7) + timedelta(seconds=1))


def test_ord04_a_wrong_token_or_a_customer_order_is_not_found() -> None:
    assert refused(GUEST_ORDER, OrderAccess(token="other")) == "NOT_FOUND"
    assert refused(GUEST_ORDER, OrderAccess(token=TOKEN + "x")) == "NOT_FOUND"
    assert refused(GUEST_ORDER, OrderAccess(token="")) == "NOT_FOUND"
    assert refused(CUSTOMER_ORDER, GUEST) == "NOT_FOUND"


def test_ord04_the_token_expires_link_days_after_the_order_closed() -> None:
    closed = NOW - timedelta(days=7)

    assert refused(GUEST_ORDER, GUEST, closed_at=closed) == "ORDER_TOKEN_EXPIRED"
    assert refused(GUEST_ORDER, GUEST, closed_at=NOW - timedelta(days=30)) == "ORDER_TOKEN_EXPIRED"
    check(GUEST_ORDER, GUEST, closed_at=closed + timedelta(microseconds=1))


def test_ord04_an_expired_link_still_needs_the_right_token() -> None:
    # A wrong token learns nothing about the order, not even that it is closed.
    assert (
        refused(GUEST_ORDER, OrderAccess(token="other"), closed_at=NOW - timedelta(days=30))
        == "NOT_FOUND"
    )


def test_ord04_the_hash_is_sha256_of_the_token() -> None:
    assert token_hash("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
