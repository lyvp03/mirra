"""CON-17..CON-20: the staff routes (B5 3-3 `GET /admin/orders`, `GET /admin/orders/{id}`,
`POST /admin/orders/{id}/{action}`, `GET /admin/inventory`, `/admin/inventory/ledger`,
`/admin/inventory/adjustments`; B5 3-4 `/admin/refunds`, `/admin/payments/{id}/refund`; B6 3-3-1).
Shapes of docs/plans/c7-staff-operations.md, ADR 0027.

The real core holds the fixture users, orders and the `mutable_orders.json` orders that CON-19
moves through the transition table (scripts/contract_core.py puts them back on every run; the
fake gets fresh copies per test). Each mutable order is used by exactly one case, so the cases
never depend on each other's order; the read-only cases run before the mutations in this file.
"""

from __future__ import annotations

import copy
import json
from typing import Any
from uuid import uuid4

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.state import AgentContext
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.staff import (
    SHOWN_AS_TABLE,
    ListOrdersArgs,
    ListOrdersTool,
    LowStockArgs,
    LowStockTool,
)
from ai_service.agent.tools.writes import UpdateOrderStatusArgs, UpdateOrderStatusTool
from ai_service.core.errors import AppError
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_store import FIXTURES_DIR
from tests.catalog_data import order_id, variant_id
from tests.contract import comparable
from tests.contract.test_orders import DETAIL_KEYS, SUMMARY_KEYS

pytestmark = pytest.mark.contract

MUTABLE = json.loads((FIXTURES_DIR / "mutable_orders.json").read_text(encoding="utf-8"))["orders"]
STAFF_EXTRA = {"receiver_name", "receiver_phone", "email", "is_guest", "phone_call_checked"}
ADMIN_SUMMARY_KEYS = SUMMARY_KEYS | STAFF_EXTRA
ADMIN_DETAIL_KEYS = DETAIL_KEYS | STAFF_EXTRA | {"actions"}
PAYMENT_KEYS = {
    "id", "method", "status", "amount", "paid_at", "gateway_ref", "txn_id", "refund_txn_ref",
    "refunded_at",
}  # fmt: skip
HISTORY_ROW_KEYS = {"status", "created_at", "note", "actor"}
ACTOR_KEYS = {"id", "full_name", "role"}
STOCK_ROW_KEYS = {
    "variant_id", "sku", "product_id", "product_slug", "product_name", "product_status", "color",
    "size", "stock", "low_stock",
}  # fmt: skip
LEDGER_ROW_KEYS = {
    "id", "created_at", "variant_id", "sku", "delta", "reason", "order_id", "order_code", "actor",
    "note",
}  # fmt: skip
REFUND_ROW_KEYS = {
    "payment_id", "order_id", "order_code", "method", "status", "amount", "paid_at", "email",
    "receiver_name", "order_status", "refund_txn_ref", "refunded_at",
}  # fmt: skip
PHONE_CHECK_NOTE = "Đã gọi xác nhận khách"
LOW_STOCK_THRESHOLD = 3  # inventory.low_stock_threshold (B5 7-2 default)
GUEST_COD = "2611030010"  # fixture: a guest's COD order awaiting confirmation, not phoned yet
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"
# The mutable orders, one per case (scripts/build_fixtures.py MUTABLE_ORDERS).
TO_CONFIRM, TO_SHIP, TO_DELIVER, TO_FAIL, TO_CANCEL, TO_CANCEL_CONFIRMED, FOR_THE_TOOL = (
    "2611300001", "2611300002", "2611300003", "2611300004", "2611300005", "2611300006",
    "2611300007",
)  # fmt: skip
TO_REFUND = "2611300008"  # a paid VietQR order the buyer cancelled
RECEIVED = variant_id("grace-top", "Trắng", "L")  # stock 18: an adjustment never makes it low


def mutable_id(code: str) -> str:
    return next(o["id"] for o in MUTABLE if o["code"] == code)


@pytest.fixture(autouse=True)
def mutable_orders(core: CoreApiClient, reference: FakeCoreApiClient) -> None:
    """The fake cores get the mutable orders the real one was given by scripts/contract_core.py."""
    for fake in (core, reference):
        if isinstance(fake, FakeCoreApiClient):
            fake.store.orders.extend(copy.deepcopy(MUTABLE))


async def listed(core: CoreApiClient, token: str | None, query: str = "") -> dict[str, Any]:
    return await core.request("GET", f"/admin/orders{query}", token)


async def detail(core: CoreApiClient, token: str | None, order_id: str) -> dict[str, Any]:
    return await core.request("GET", f"/admin/orders/{order_id}", token)


async def act(
    core: CoreApiClient, token: str | None, order_id: str, action: str, body: dict | None = None
) -> dict[str, Any]:
    return await core.request("POST", f"/admin/orders/{order_id}/{action}", token, body or {})


async def refused(call) -> str:
    with pytest.raises(AppError) as caught:
        await call
    return caught.value.code


def by_code(page: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Summaries by code: newest first is checked apart, so orders placed in the same second may
    come in either order."""
    return {item["code"]: comparable.order_summary(item) for item in page["items"]}


def newest_first(page: dict[str, Any]) -> bool:
    stamps = [comparable.instant(item["created_at"]) for item in page["items"]]
    return stamps == sorted(stamps, reverse=True)


def runtime(token: str, role: Role = Role.STAFF) -> ToolRuntime:
    context = AgentContext(
        conversation_id=uuid4(),
        role=role,
        user_id=uuid4(),
        guest_session_id=None,
        access_token=token,
        trace_id="contract",
    )
    return ToolRuntime(context)


# --------------------------------------------------------------------------- CON-17


@pytest.mark.parametrize("key", ["staff_hoa", "admin_minh"])
async def test_con17_every_order_newest_first(core, sign_in, reference, key) -> None:
    page = await listed(core, await sign_in(key), "?page_size=50")
    expected = await listed(reference, reference.token_for(key), "?page_size=50")

    assert set(page) == {"items", "page", "page_size", "total"}  # B5 1-3
    assert by_code(page) == by_code(expected)
    assert page["total"] == expected["total"] == len(reference.store.orders)
    assert newest_first(page)
    assert all(set(o) == ADMIN_SUMMARY_KEYS for o in page["items"])


@pytest.mark.parametrize(
    "query",
    [
        "?status=AWAITING_CONFIRMATION",
        "?status=DELIVERED",
        "?q=2611030002",  # code
        "?q=0900000099",  # phone
        "?q=cus.mai%40example.com",  # e-mail
        "?status=RETURNED&q=cus.mai%40example.com",
        "?payment_status=REFUND_REQUIRED",
        "?payment_method=VIETQR&status=DELIVERED",
        "?from=2026-11-28&to=2026-11-30",
    ],
)
async def test_con17_filters_find_the_same_orders(core, sign_in, reference, query) -> None:
    page = await listed(core, await sign_in("staff_hoa"), query)
    expected = await listed(reference, reference.token_for("staff_hoa"), query)

    assert by_code(page) == by_code(expected)
    assert 0 < page["total"] == expected["total"]
    assert newest_first(page)


async def test_con17_the_guest_cod_summary(core, sign_in) -> None:
    [guest] = (await listed(core, await sign_in("staff_hoa"), f"?q={GUEST_COD}"))["items"]

    assert (guest["is_guest"], guest["phone_call_checked"]) == (True, False)
    assert (guest["receiver_name"], guest["receiver_phone"]) == ("Vũ Thị Thu", "0900000099")
    assert guest["email"] == "guest.thu@example.com"
    assert guest["payment"] == {"method": "COD", "status": "UNPAID"}
    assert guest["status"] == "AWAITING_CONFIRMATION"


async def test_con17_nothing_matches(core, sign_in) -> None:
    page = await listed(core, await sign_in("staff_hoa"), "?q=khong-co-don-nao")

    assert (page["items"], page["total"]) == ([], 0)


async def test_con17_customers_and_guests_are_refused(core, sign_in) -> None:
    assert await refused(listed(core, await sign_in("cus_lan"))) == "FORBIDDEN"
    assert await refused(listed(core, None)) == "UNAUTHENTICATED"


async def test_con17_list_orders_tool(core, sign_in, reference) -> None:
    args = ListOrdersArgs(status="AWAITING_CONFIRMATION", limit=10)
    result = await ListOrdersTool(core).run(args, runtime(await sign_in("staff_hoa")))
    expected = await ListOrdersTool(reference).run(args, runtime(reference.token_for("staff_hoa")))

    assert result.content == expected.content
    assert f"Đơn {GUEST_COD}" in result.content and "bắt buộc gọi trước" in result.content
    # 02, 10 and two mutable ones; then the note that the rows are shown as a table (ADR 0043).
    assert result.content.endswith(f"Tổng số đơn khớp bộ lọc: {4}\n{SHOWN_AS_TABLE}")


# --------------------------------------------------------------------------- CON-18


async def test_con18_the_detail_shape(core, sign_in, reference) -> None:
    answer = await detail(core, await sign_in("staff_hoa"), order_id(GUEST_COD))
    expected = await detail(reference, reference.token_for("staff_hoa"), order_id(GUEST_COD))

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert set(answer) == ADMIN_DETAIL_KEYS
    assert set(answer["payment"]) == PAYMENT_KEYS
    assert (answer["is_guest"], answer["phone_call_checked"], answer["can_cancel"]) == (
        True,
        False,
        True,
    )
    assert set(answer["actions"]) == {"confirm", "cancel"}  # Staff from AWAITING_CONFIRMATION
    assert [(h["status"], h["actor"]) for h in answer["history"]] == [
        ("AWAITING_CONFIRMATION", None)
    ]
    assert all(set(h) == HISTORY_ROW_KEYS for h in answer["history"])


async def test_con18_staff_rows_name_their_actor_and_the_payment_its_gateway(
    core, sign_in, reference
) -> None:
    code = order_id("2611030003")  # VietQR, paid, confirmed by the staff member
    answer = await detail(core, await sign_in("admin_minh"), code)
    expected = await detail(reference, reference.token_for("admin_minh"), code)

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    confirmed = answer["history"][-1]
    assert confirmed["status"] == "CONFIRMED" and set(confirmed["actor"]) == ACTOR_KEYS
    assert confirmed["actor"]["full_name"] == "Phạm Thị Hoa"
    assert confirmed["actor"]["role"] == "STAFF"
    assert all(h["actor"] is None for h in answer["history"][:-1])  # system rows
    payment = answer["payment"]
    assert (payment["gateway_ref"], payment["txn_id"]) == ("fake-2611030003", "FAKE2611030003")
    assert (payment["refund_txn_ref"], payment["refunded_at"]) == (None, None)
    assert set(answer["actions"]) == {"ship", "cancel"}  # Admin also cancels a CONFIRMED order
    assert answer["phone_call_checked"] is False


async def test_con18_a_customers_order_shows_the_account_email(core, sign_in, reference) -> None:
    answer = await detail(core, await sign_in("admin_minh"), order_id("2611030006"))
    expected = await detail(reference, reference.token_for("admin_minh"), order_id("2611030006"))

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert (answer["is_guest"], answer["email"]) == (False, "cus.mai@example.com")
    assert {i["product_name"] for i in answer["items"]} == {"Iris Midi Dress", "Birdie Bag"}


async def test_con18_refusals(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")

    assert await refused(detail(core, staff, UNKNOWN_ID)) == "NOT_FOUND"
    assert await refused(detail(core, await sign_in("cus_lan"), order_id(GUEST_COD))) == "FORBIDDEN"
    assert await refused(detail(core, None, order_id(GUEST_COD))) == "UNAUTHENTICATED"


# --------------------------------------------------------------------------- CON-20
# Read-only, so it runs before the mutations of CON-19 on the real core.


async def test_con20_low_stock_rows(core, sign_in, reference) -> None:
    query = "/admin/inventory?low_stock=true&page_size=100"  # more than 20 SKUs are low
    page = await core.request("GET", query, await sign_in("staff_hoa"))
    expected = await reference.request("GET", query, reference.token_for("staff_hoa"))

    assert set(page) == {"items", "page", "page_size", "total"}
    rows = {row["variant_id"]: row for row in page["items"]}
    assert rows == {row["variant_id"]: row for row in expected["items"]}
    assert page["total"] == expected["total"] == len(rows) > 0
    assert all(set(row) == STOCK_ROW_KEYS and row["low_stock"] is True for row in page["items"])
    assert {row["product_status"] for row in rows.values()} == {"PUBLISHED", "HIDDEN"}
    assert all(
        type(row["stock"]) is int and row["stock"] <= LOW_STOCK_THRESHOLD for row in rows.values()
    )
    stocks = [row["stock"] for row in page["items"]]
    assert stocks == sorted(stocks)  # lowest first
    assert any(row["stock"] == 0 for row in rows.values())  # the sold-out fixture variants


async def test_con20_paging_and_roles(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    first = await core.request("GET", "/admin/inventory?low_stock=true&page_size=3", staff)

    assert len(first["items"]) == 3 and (first["page"], first["page_size"]) == (1, 3)
    assert await refused(core.request("GET", "/admin/inventory?low_stock=true", None)) == (
        "UNAUTHENTICATED"
    )
    customer = await sign_in("cus_lan")
    assert await refused(core.request("GET", "/admin/inventory?low_stock=true", customer)) == (
        "FORBIDDEN"
    )


async def test_con20_low_stock_tool(core, sign_in, reference) -> None:
    args = LowStockArgs(limit=5)
    result = await LowStockTool(core).run(args, runtime(await sign_in("staff_hoa")))
    expected = await LowStockTool(reference).run(args, runtime(reference.token_for("staff_hoa")))

    assert result.content == expected.content
    lines = result.content.splitlines()
    # 5 rows, the total, then the note that the rows are shown as a table (ADR 0043).
    assert len(lines) == 7 and lines[0].endswith("còn 0")
    assert lines[-2].startswith("Tổng số SKU sắp hết: ")
    assert lines[-1] == SHOWN_AS_TABLE


# --------------------------------------------------------------------------- CON-19 (mutations)


async def test_con19_confirm_needs_the_phone_check_for_a_guest_cod_order(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    order = mutable_id(TO_CONFIRM)

    assert await refused(act(core, staff, order, "confirm")) == "PHONE_CHECK_REQUIRED"  # BR13
    assert (await detail(core, staff, order))["status"] == "AWAITING_CONFIRMATION"
    answer = await act(core, staff, order, "confirm", {"phone_call_checked": True})

    assert set(answer) == ADMIN_DETAIL_KEYS
    assert (answer["status"], answer["phone_call_checked"], answer["can_cancel"]) == (
        "CONFIRMED",
        True,
        False,
    )
    assert [h["status"] for h in answer["history"]] == ["AWAITING_CONFIRMATION", "CONFIRMED"]
    confirmed = answer["history"][-1]
    assert set(confirmed) == HISTORY_ROW_KEYS and confirmed["note"] == PHONE_CHECK_NOTE
    assert comparable.instant(confirmed["created_at"]) is not None
    assert confirmed["actor"]["full_name"] == "Phạm Thị Hoa"
    assert confirmed["actor"]["role"] == "STAFF"
    assert set(answer["actions"]) == {"ship"}


async def test_con19_ship_takes_the_tracking_number(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    order = mutable_id(TO_SHIP)

    answer = await act(core, staff, order, "ship", {"tracking_no": "VD2611300002"})

    assert (answer["status"], answer["tracking_no"]) == ("SHIPPING", "VD2611300002")
    assert answer["history"][-1]["status"] == "SHIPPING"
    assert answer["payment"]["status"] == "UNPAID"
    assert set(answer["actions"]) == {"deliver", "delivery-failed"}


async def test_con19_deliver_collects_cod(core, sign_in) -> None:
    answer = await act(core, await sign_in("staff_hoa"), mutable_id(TO_DELIVER), "deliver")

    assert answer["status"] == "DELIVERED"
    assert (answer["payment"]["method"], answer["payment"]["status"]) == ("COD", "PAID")
    paid_at = comparable.instant(answer["payment"]["paid_at"])
    assert paid_at is not None
    assert answer["history"][-1]["status"] == "DELIVERED"


async def test_con19_delivery_failed_then_returned(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    order = mutable_id(TO_FAIL)

    assert await refused(act(core, staff, order, "delivery-failed", {})) == "VALIDATION_ERROR"
    failed = await act(core, staff, order, "delivery-failed", {"reason": "Không liên lạc được"})
    returned = await act(core, staff, order, "return")

    assert failed["status"] == "DELIVERY_FAILED"
    assert failed["history"][-1] | {"created_at": None, "actor": None} == {
        "status": "DELIVERY_FAILED",
        "created_at": None,
        "note": "Không liên lạc được",
        "actor": None,
    }
    assert failed["history"][-1]["actor"]["role"] == "STAFF"
    assert returned["status"] == "RETURNED" and returned["payment"]["status"] == "UNPAID"
    assert [h["status"] for h in returned["history"][-2:]] == ["DELIVERY_FAILED", "RETURNED"]


async def test_con19_staff_cancel_an_order_awaiting_confirmation(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    order = mutable_id(TO_CANCEL)

    assert await refused(act(core, staff, order, "cancel", {})) == "VALIDATION_ERROR"
    answer = await act(core, staff, order, "cancel", {"reason": "Khách không nghe máy"})

    assert (answer["status"], answer["can_cancel"]) == ("CANCELLED", False)
    assert answer["history"][-1]["note"] == "Khách không nghe máy"
    assert answer["payment"]["status"] == "UNPAID"  # nothing to refund for COD


async def test_con19_only_an_admin_cancels_a_confirmed_order(core, sign_in) -> None:
    order = mutable_id(TO_CANCEL_CONFIRMED)
    staff, admin = await sign_in("staff_hoa"), await sign_in("admin_minh")
    body = {"reason": "Hết vải"}

    assert await refused(act(core, staff, order, "cancel", body)) == "INVALID_TRANSITION"
    assert (await detail(core, staff, order))["status"] == "CONFIRMED"
    answer = await act(core, admin, order, "cancel", body)

    assert answer["status"] == "CANCELLED" and answer["history"][-1]["note"] == "Hết vải"


@pytest.mark.parametrize(
    ("code", "action", "body"),
    [
        ("2611030002", "deliver", {}),  # awaiting confirmation: not shipped yet
        ("2611030005", "ship", {"tracking_no": "VD0"}),  # delivered is final
        ("2611030001", "confirm", {}),  # not paid yet (VietQR)
        ("2611030004", "return", {}),  # shipping: a failure must be recorded first
    ],
)
async def test_con19_transitions_outside_the_table(core, sign_in, code, action, body) -> None:
    staff = await sign_in("staff_hoa")

    assert await refused(act(core, staff, order_id(code), action, body)) == "INVALID_TRANSITION"
    assert (await detail(core, staff, order_id(code)))["status"] == FIXTURE_STATUS[code]


FIXTURE_STATUS = {
    "2611030001": "AWAITING_PAYMENT",
    "2611030002": "AWAITING_CONFIRMATION",
    "2611030004": "SHIPPING",
    "2611030005": "DELIVERED",
}


async def test_con19_actions_check_the_order_and_the_role(core, sign_in) -> None:
    assert (
        await refused(act(core, await sign_in("staff_hoa"), UNKNOWN_ID, "confirm")) == "NOT_FOUND"
    )
    customer = await sign_in("cus_lan")
    assert await refused(act(core, customer, order_id(GUEST_COD), "confirm")) == "FORBIDDEN"
    assert await refused(act(core, None, order_id(GUEST_COD), "confirm")) == "UNAUTHENTICATED"


async def test_con19_a_received_delivery_and_its_ledger_row(core, sign_in) -> None:
    staff = await sign_in("staff_hoa")
    # By `q`: the real catalogue holds many more SKUs than one page of the fixtures' subset.
    stock = await core.request("GET", "/admin/inventory?q=grace&page_size=100", staff)
    before = next(r["stock"] for r in stock["items"] if r["variant_id"] == RECEIVED)
    body = {"variant_id": RECEIVED, "delta": 2, "reason": "RECEIVE", "note": "Nhập kho đợt 2"}

    row = await core.request("POST", "/admin/inventory/adjustments", staff, body)

    assert set(row) == STOCK_ROW_KEYS
    assert (row["variant_id"], row["stock"], row["low_stock"]) == (RECEIVED, before + 2, False)
    assert (row["product_slug"], row["product_status"]) == ("grace-top", "PUBLISHED")
    page = await core.request("GET", f"/admin/inventory/ledger?variant_id={RECEIVED}", staff)
    assert set(page) == {"items", "page", "page_size", "total"}
    [ledger] = page["items"]
    assert set(ledger) == LEDGER_ROW_KEYS
    assert (ledger["delta"], ledger["reason"], ledger["note"]) == (2, "RECEIVE", "Nhập kho đợt 2")
    assert (ledger["order_id"], ledger["order_code"]) == (None, None)
    assert set(ledger["actor"]) == {"id", "full_name"}  # LedgerRow (plan C7, no role)
    assert ledger["actor"]["full_name"] == "Phạm Thị Hoa"
    assert comparable.instant(ledger["created_at"])
    # Without a variant: the rows of all of them, newest first.
    everything = await core.request("GET", "/admin/inventory/ledger?page_size=100", staff)
    assert everything["total"] >= page["total"]
    assert ledger["id"] in {row["id"] for row in everything["items"]}
    too_far = {"variant_id": RECEIVED, "delta": -1000, "reason": "ADJUST", "note": "Kiểm kê"}
    refusal = core.request("POST", "/admin/inventory/adjustments", staff, too_far)
    assert await refused(refusal) == "INVALID_QUANTITY"
    zero = {"variant_id": RECEIVED, "delta": 0, "reason": "RECEIVE"}
    refusal = core.request("POST", "/admin/inventory/adjustments", staff, zero)
    assert await refused(refusal) == "VALIDATION_ERROR"


def refund_rows(page: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        r["order_code"]: {**r, "paid_at": comparable.instant(r["paid_at"])} for r in page["items"]
    }


async def test_con19_refund_due_then_recorded(core, sign_in, reference) -> None:
    admin = await sign_in("admin_minh")
    due = await core.request("GET", "/admin/refunds?page_size=50", admin)
    expected = await reference.request(
        "GET", "/admin/refunds?page_size=50", reference.token_for("admin_minh")
    )

    rows = refund_rows(due)
    assert rows == refund_rows(expected)
    assert all(set(r) == REFUND_ROW_KEYS for r in rows.values())
    assert all(r["status"] == "REFUND_REQUIRED" for r in rows.values())
    row = rows[TO_REFUND]
    assert (row["method"], row["order_status"]) == ("VIETQR", "CANCELLED")
    assert row["email"] == "guest.mutable@example.com"

    body = {"refund_txn_ref": "FT2611300008", "note": "Đã chuyển khoản"}
    done = await core.request("POST", f"/admin/payments/{row['payment_id']}/refund", admin, body)

    assert set(done) == REFUND_ROW_KEYS
    assert (done["status"], done["refund_txn_ref"]) == ("REFUNDED", "FT2611300008")
    assert done["payment_id"] == row["payment_id"]
    assert comparable.instant(done["refunded_at"]) is not None
    again = core.request("POST", f"/admin/payments/{row['payment_id']}/refund", admin, body)
    assert await refused(again) == "INVALID_TRANSITION"
    refunded = await core.request("GET", "/admin/refunds?status=REFUNDED", admin)
    assert TO_REFUND in {r["order_code"] for r in refunded["items"]}
    still_due = await core.request("GET", "/admin/refunds", admin)
    assert TO_REFUND not in {r["order_code"] for r in still_due["items"]}
    staff = await sign_in("staff_hoa")
    assert await refused(core.request("GET", "/admin/refunds", staff)) == "FORBIDDEN"  # Admin only


async def test_con19_update_order_status_tool(core, sign_in) -> None:
    staff = runtime(await sign_in("staff_hoa"))
    args = UpdateOrderStatusArgs(
        order_code=FOR_THE_TOOL, action="delivery_failed", reason="Vắng nhà"
    )

    result = await UpdateOrderStatusTool(core).run(args, staff)

    assert result.content == f"Đơn {FOR_THE_TOOL} đã chuyển sang Giao thất bại."
    after = await detail(core, staff.context.access_token, mutable_id(FOR_THE_TOOL))
    assert after["status"] == "DELIVERY_FAILED" and after["history"][-1]["note"] == "Vắng nhà"
