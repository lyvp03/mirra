"""CON-13..CON-15: the customer's orders (B5 3-2 `GET /orders`, `GET /orders/{code}`; plan c5
sections 2, 6 and 7; ADR 0025 D5, D10).

The real core holds the fixture orders too (scripts/contract_core.py inserts them by SQL). The
cases only read, so nothing is put back. Guest access (`X-Order-Token`) is core's own test: the
fake has no headers (plan c5 section 9).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.state import AgentContext
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.orders import NO_ORDERS, GetMyOrdersArgs, GetMyOrdersTool
from ai_service.core.errors import AppError
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.contract import comparable
from tests.contract.conftest import SignIn

pytestmark = pytest.mark.contract

LAN_CODES = ["2611030001", "2611030002", "2611030003", "2611030004", "2611030005"]  # newest first
MAI_DELIVERED = "2611030006"
PAGE_KEYS = {"items", "page", "page_size", "total"}
SUMMARY_KEYS = {
    "id", "code", "status", "created_at", "subtotal", "total", "item_count", "thumbnail_url",
    "payment", "tracking_no",
}  # fmt: skip
DETAIL_KEYS = SUMMARY_KEYS | {
    "items", "shipping_fee", "receiver_name", "receiver_phone", "street", "ward_code",
    "ward_name", "province_name", "history", "can_cancel",
}  # fmt: skip
ITEM_KEYS = {
    "variant_id", "product_slug", "product_name", "color", "size", "unit_price", "quantity",
    "thumbnail_url", "review",
}  # fmt: skip


async def orders_of(core: CoreApiClient, token: str | None, query: str = "") -> dict[str, Any]:
    return await core.request("GET", f"/orders{query}", token)


async def order(core: CoreApiClient, token: str | None, code: str) -> dict[str, Any]:
    return await core.request("GET", f"/orders/{code}", token)


async def refused(call) -> str:
    with pytest.raises(AppError) as caught:
        await call
    return caught.value.code


async def same_page_as_reference(
    core: CoreApiClient, sign_in: SignIn, reference: FakeCoreApiClient, key: str, query: str = ""
) -> dict[str, Any]:
    answer = await orders_of(core, await sign_in(key), query)
    expected = await orders_of(reference, reference.token_for(key), query)
    assert comparable.order_page(answer) == comparable.order_page(expected)
    return answer


# --------------------------------------------------------------------------- CON-13


async def test_con13_the_page_shape_newest_first(core, sign_in, reference) -> None:
    page = await same_page_as_reference(core, sign_in, reference, "cus_lan")

    assert set(page) == PAGE_KEYS  # B5 1-3
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 5)
    assert [o["code"] for o in page["items"]] == LAN_CODES
    assert all(set(o) == SUMMARY_KEYS for o in page["items"])


async def test_con13_the_summary_fields(core, sign_in) -> None:
    page = await orders_of(core, await sign_in("cus_lan"), "?status=SHIPPING")

    [shipping] = page["items"]
    assert (shipping["code"], shipping["status"]) == ("2611030004", "SHIPPING")
    assert (shipping["subtotal"], shipping["total"], shipping["item_count"]) == (
        910_000,
        940_000,
        1,
    )
    assert shipping["payment"] == {"method": "COD", "status": "UNPAID"}
    assert shipping["tracking_no"] == "VD0000000004"
    assert comparable.image_path(shipping["thumbnail_url"]).endswith(".webp")


async def test_con13_status_filter_and_paging(core, sign_in, reference) -> None:
    delivered = await same_page_as_reference(
        core, sign_in, reference, "cus_lan", "?status=DELIVERED"
    )
    second = await same_page_as_reference(
        core, sign_in, reference, "cus_lan", "?page_size=2&page=2"
    )

    assert [o["code"] for o in delivered["items"]] == ["2611030005"] and delivered["total"] == 1
    assert [o["code"] for o in second["items"]] == LAN_CODES[2:4]
    assert (second["page"], second["page_size"], second["total"]) == (2, 2, 5)


async def test_con13_a_new_customer_has_no_orders(core, sign_in) -> None:
    page = await orders_of(core, await sign_in("cus_new"))

    assert page == {"items": [], "page": 1, "page_size": 20, "total": 0}


# --------------------------------------------------------------------------- CON-14


async def test_con14_the_detail_fields(core, sign_in, reference) -> None:
    answer = await order(core, await sign_in("cus_lan"), "2611030002")
    expected = await order(reference, reference.token_for("cus_lan"), "2611030002")

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert set(answer) == DETAIL_KEYS
    assert set(answer["payment"]) == {"method", "status", "amount", "paid_at"}
    [item] = answer["items"]
    assert set(item) == ITEM_KEYS
    assert (item["product_slug"], item["product_name"]) == ("aurelia-top", "Aurelia Top")
    assert (item["color"], item["size"], item["quantity"]) == ("Vàng bơ", "S", 1)
    assert (
        answer["payment"]["amount"]
        == answer["total"]
        == answer["subtotal"] + answer["shipping_fee"]
    )
    assert (answer["ward_code"], answer["ward_name"]) == ("00004", "Phường Ba Đình")
    assert answer["province_name"] == "Thành phố Hà Nội" and answer["street"] == "12 Phố Huế"
    assert answer["can_cancel"] is True  # AWAITING_CONFIRMATION


async def test_con14_history_oldest_first_and_can_cancel(core, sign_in, reference) -> None:
    answer = await order(core, await sign_in("cus_lan"), "2611030005")
    expected = await order(reference, reference.token_for("cus_lan"), "2611030005")

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert [h["status"] for h in answer["history"]] == [
        "AWAITING_CONFIRMATION", "CONFIRMED", "SHIPPING", "DELIVERED",
    ]  # fmt: skip
    assert all(set(h) == {"status", "created_at", "note"} for h in answer["history"])
    stamps = [comparable.instant(h["created_at"]) for h in answer["history"]]
    assert stamps == sorted(stamps) and stamps[0] == comparable.instant(answer["created_at"])
    assert answer["payment"]["status"] == "PAID" and answer["payment"]["paid_at"] is not None
    assert answer["can_cancel"] is False


async def test_con14_another_customers_order_is_not_found(core, sign_in) -> None:
    token = await sign_in("cus_lan")

    assert await refused(order(core, token, MAI_DELIVERED)) == "NOT_FOUND"
    assert await refused(order(core, token, "2611030010")) == "NOT_FOUND"  # a guest's
    assert await refused(order(core, token, "2611039999")) == "NOT_FOUND"


async def test_con14_no_token_is_unauthenticated(core) -> None:
    assert await refused(orders_of(core, None)) == "UNAUTHENTICATED"
    assert await refused(order(core, None, "2611030002")) == "UNAUTHENTICATED"


@pytest.mark.parametrize("key", ["staff_hoa", "admin_minh"])
async def test_con14_staff_and_admin_have_no_orders_of_their_own(core, sign_in, key) -> None:
    token = await sign_in(key)

    assert await refused(orders_of(core, token)) == "FORBIDDEN"  # ADR 0025 D10
    assert await refused(order(core, token, "2611030002")) == "FORBIDDEN"


# --------------------------------------------------------------------------- CON-16
# Plan c6 sections 6-7, ADR 0026 D10: the payment of a VietQR order as the detail shows it. On the
# real core the cases also prove the expiry job left the fixtures alone (ORDER_EXPIRY_ENABLED=false
# in scripts/contract_core.py): order 2611030001 is still awaiting its payment.


async def test_con16_an_unpaid_vietqr_order_awaits_payment(core, sign_in, reference) -> None:
    answer = await order(core, await sign_in("cus_lan"), "2611030001")
    expected = await order(reference, reference.token_for("cus_lan"), "2611030001")

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert answer["status"] == "AWAITING_PAYMENT" and answer["can_cancel"] is True
    assert answer["payment"] == {
        "method": "VIETQR",
        "status": "UNPAID",
        "amount": answer["total"],
        "paid_at": None,
    }
    assert [h["status"] for h in answer["history"]] == ["AWAITING_PAYMENT"]


async def test_con16_a_paid_vietqr_order_has_its_paid_at(core, sign_in, reference) -> None:
    answer = await order(core, await sign_in("cus_lan"), "2611030003")
    expected = await order(reference, reference.token_for("cus_lan"), "2611030003")

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert answer["status"] == "CONFIRMED" and answer["can_cancel"] is False
    payment = answer["payment"]
    assert (payment["method"], payment["status"], payment["amount"]) == (
        "VIETQR",
        "PAID",
        1_180_000,
    )
    paid_at = comparable.instant(payment["paid_at"])
    assert paid_at is not None
    # Paid when the order left AWAITING_PAYMENT (plan c6: MARK_PAID on the SYSTEM row).
    confirmed = next(h for h in answer["history"] if h["status"] == "AWAITING_CONFIRMATION")
    assert paid_at == comparable.instant(confirmed["created_at"])


# --------------------------------------------------------------------------- CON-24
# Plan c9 section 7: every order line carries its review (`{rating, content, hidden, created_at}`
# or null); the fixture orders have none.


@pytest.mark.parametrize(("key", "code"), [("cus_lan", "2611030005"), ("cus_mai", "2611030006")])
async def test_con24_every_line_has_a_review_field(core, sign_in, reference, key, code) -> None:
    answer = await order(core, await sign_in(key), code)
    expected = await order(reference, reference.token_for(key), code)

    assert comparable.order_detail(answer) == comparable.order_detail(expected)
    assert answer["items"] and all("review" in item for item in answer["items"])
    assert all(item["review"] is None for item in answer["items"])  # nothing reviewed yet


# --------------------------------------------------------------------------- CON-15


def runtime(token: str) -> ToolRuntime:
    context = AgentContext(
        conversation_id=uuid4(),
        role=Role.CUSTOMER,
        user_id=uuid4(),
        guest_session_id=None,
        access_token=token,
        trace_id="contract",
    )
    return ToolRuntime(context)


async def test_con15_get_my_orders_lists_the_five_newest(core, sign_in, reference) -> None:
    result = await GetMyOrdersTool(core).run(GetMyOrdersArgs(), runtime(await sign_in("cus_lan")))
    expected = await GetMyOrdersTool(reference).run(
        GetMyOrdersArgs(), runtime(reference.token_for("cus_lan"))
    )

    assert result.content == expected.content
    lines = result.content.splitlines()
    assert [line.split(",")[0] for line in lines] == [f"- Đơn {code}" for code in LAN_CODES]
    assert "mã vận đơn VD0000000004" in lines[3]


async def test_con15_get_my_orders_one_detail(core, sign_in, reference) -> None:
    args = GetMyOrdersArgs(order_code="2611030003")
    result = await GetMyOrdersTool(core).run(args, runtime(await sign_in("cus_lan")))
    expected = await GetMyOrdersTool(reference).run(args, runtime(reference.token_for("cus_lan")))

    assert result.content == expected.content
    assert "Phí giao hàng 30.000đ" in result.content
    assert "1 x Aurelia Pants" in result.content and "1 x Aurelia Top" in result.content


async def test_con15_a_new_customer_has_no_orders(core, sign_in) -> None:
    result = await GetMyOrdersTool(core).run(GetMyOrdersArgs(), runtime(await sign_in("cus_new")))

    assert result.content == NO_ORDERS == "Khách chưa có đơn hàng nào."
