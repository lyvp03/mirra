"""FC-05..FC-09: cart, orders, admin actions, inventory, reports and internal routes."""

from __future__ import annotations

import pytest

from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.catalog_data import order_id, user_id, variant_id

GRACE_S = variant_id("grace-top", "Trắng", "S")
UNKNOWN_VARIANT = "99999999-0000-4000-8000-000000000000"
SOLD_OUT = variant_id("fleur-top", "Kem", "L")
HIDDEN = variant_id("ingrid-blazer", "Kem", "M")


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


async def code_of(call) -> str:
    with pytest.raises(AppError) as exc:
        await call
    return exc.value.code


def stock(core: FakeCoreApiClient, vid: str) -> int:
    return core.store.variants[vid][1]["stock"]


# --------------------------------------------------------------------------- FC-05 cart


async def test_fc05_put_sets_the_quantity(core: FakeCoreApiClient) -> None:
    lan = core.token_for("cus_lan")
    await core.request("PUT", f"/cart/items/{GRACE_S}", lan, {"quantity": 3})
    cart = await core.request("PUT", f"/cart/items/{GRACE_S}", lan, {"quantity": 2})
    [line] = [i for i in cart["items"] if i["variant_id"] == GRACE_S]
    assert line["quantity"] == 2
    assert cart["subtotal"] == sum(i["unit_price"] * i["quantity"] for i in cart["items"])


async def test_fc05_carts_are_per_user_and_removable(core: FakeCoreApiClient) -> None:
    new = core.token_for("cus_new")
    assert (await core.request("GET", "/cart", new))["items"] == []
    await core.request("PUT", f"/cart/items/{GRACE_S}", new, {"quantity": 1})
    assert (await core.request("DELETE", f"/cart/items/{GRACE_S}", new))["items"] == []


@pytest.mark.parametrize(
    ("variant", "quantity", "code"),
    [
        (GRACE_S, 0, "VALIDATION_ERROR"),
        (GRACE_S, 11, "VALIDATION_ERROR"),  # BR05
        (SOLD_OUT, 1, "OUT_OF_STOCK"),
        (HIDDEN, 1, "PRODUCT_UNAVAILABLE"),
        ("00000000-0000-4000-8000-000000000000", 1, "NOT_FOUND"),
    ],
)
async def test_fc05_cart_errors(core, variant, quantity, code) -> None:
    call = core.request(
        "PUT", f"/cart/items/{variant}", core.token_for("cus_new"), {"quantity": quantity}
    )
    assert await code_of(call) == code


# --------------------------------------------------------------------------- PAC-20 fake parity
# Plan c4 section 2 and ADR 0021: the line core answers, the stock rules, merge.

SKIRT_S = variant_id("daisy-skirt", "Kem hoa nhí", "S")  # stock 24


async def put(core: FakeCoreApiClient, key: str, vid: str, quantity: int) -> dict:
    return await core.request(
        "PUT", f"/cart/items/{vid}", core.token_for(key), {"quantity": quantity}
    )


async def test_pac20_a_line_carries_the_c4_fields(core: FakeCoreApiClient) -> None:
    cart = await core.request("GET", "/cart", core.token_for("cus_lan"))

    [line] = cart["items"]
    product = core.store.slugs["grace-top"]
    assert line == {
        "variant_id": GRACE_S,
        "product_id": product["id"],
        "product_slug": "grace-top",
        "product_name": "Grace Top",
        "color": "Trắng",
        "size": "S",
        "quantity": 1,
        "unit_price": 370_000,
        "original_price": 370_000,
        "thumbnail_url": next(i["url"] for i in product["images"] if i["color"] == "Trắng"),
        "in_stock": True,
        "available": None,
        "purchasable": True,
    }
    assert cart["subtotal"] == 370_000


async def test_pac20_a_promotion_lowers_the_unit_price_not_the_original(core) -> None:
    sale = core.store.slugs["daisy-top"]
    cart = await put(core, "cus_new", sale["variants"][0]["id"], 2)

    [line] = cart["items"]
    assert (line["unit_price"], line["original_price"]) == (sale["sale_price"], sale["price"])
    assert cart["subtotal"] == 2 * sale["sale_price"]


async def test_pac20_the_thumbnail_falls_back_to_the_product_photo(core) -> None:
    product = core.store.slugs["grace-top"]
    others = [i for i in product["images"] if i["color"] != "Trắng"]
    product["images"] = others or [{**product["images"][0], "color": "Đen"}]

    [line] = (await core.request("GET", "/cart", core.token_for("cus_lan")))["items"]

    assert line["thumbnail_url"] == product["images"][0]["url"]
    product["images"] = []
    [line] = (await core.request("GET", "/cart", core.token_for("cus_lan")))["items"]
    assert line["thumbnail_url"] is None


async def test_pac20_stock_below_the_quantity_is_available_for_the_warning(core) -> None:
    await put(core, "cus_new", GRACE_S, 5)
    core.store.variants[GRACE_S][1]["stock"] = 2  # sold elsewhere: the cart reserves nothing

    [line] = (await core.request("GET", "/cart", core.token_for("cus_new")))["items"]

    assert (line["in_stock"], line["available"], line["purchasable"]) == (False, 2, True)
    core.store.variants[GRACE_S][1]["stock"] = 0
    [line] = (await core.request("GET", "/cart", core.token_for("cus_new")))["items"]
    assert (line["in_stock"], line["available"]) == (False, 0)


async def test_pac20_a_hidden_product_is_not_purchasable_nor_counted(core) -> None:
    await put(core, "cus_new", GRACE_S, 1)
    await put(core, "cus_new", SKIRT_S, 2)
    core.store.slugs["grace-top"]["status"] = "HIDDEN"

    cart = await core.request("GET", "/cart", core.token_for("cus_new"))

    hidden, kept = cart["items"]
    assert (hidden["purchasable"], hidden["unit_price"]) == (False, None)
    assert hidden["original_price"] == 370_000  # still shown, struck through
    assert kept["purchasable"] is True
    assert cart["subtotal"] == 2 * kept["unit_price"]


async def test_pac20_lowering_above_the_stock_is_allowed_raising_is_not(core) -> None:
    await put(core, "cus_new", GRACE_S, 5)
    core.store.variants[GRACE_S][1]["stock"] = 2

    assert (await put(core, "cus_new", GRACE_S, 4))["items"][0]["quantity"] == 4
    assert (await put(core, "cus_new", GRACE_S, 4))["items"][0]["quantity"] == 4  # unchanged
    assert await code_of(put(core, "cus_new", GRACE_S, 5)) == "OUT_OF_STOCK"
    assert (await put(core, "cus_new", GRACE_S, 2))["items"][0]["quantity"] == 2
    assert await code_of(put(core, "cus_new", GRACE_S, 3)) == "OUT_OF_STOCK"


async def test_pac20_a_hidden_product_cannot_be_changed_even_lower(core) -> None:
    await put(core, "cus_new", GRACE_S, 3)
    core.store.slugs["grace-top"]["status"] = "HIDDEN"

    assert await code_of(put(core, "cus_new", GRACE_S, 1)) == "PRODUCT_UNAVAILABLE"
    cart = await core.request("DELETE", f"/cart/items/{GRACE_S}", core.token_for("cus_new"))
    assert cart == {"items": [], "subtotal": 0}  # removing is always possible


async def test_pac20_delete_of_an_absent_line_answers_the_cart(core) -> None:
    cart = await core.request("DELETE", f"/cart/items/{UNKNOWN_VARIANT}", core.token_for("cus_lan"))

    assert [i["variant_id"] for i in cart["items"]] == [GRACE_S]


MERGE = "/cart/merge"


async def merge(core: FakeCoreApiClient, key: str, lines: list[tuple[str, int]]) -> dict:
    body = {"lines": [{"variant_id": v, "quantity": q} for v, q in lines]}
    return await core.request("POST", MERGE, core.token_for(key), body)


async def test_pac20_merge_sums_caps_and_reports_what_it_skipped(core) -> None:
    other = SKIRT_S
    answer = await merge(
        core,
        "cus_lan",  # already 1 Grace Top S
        [(GRACE_S, 4), (GRACE_S, 3), (other, 9), (other, 9), (UNKNOWN_VARIANT, 1), (HIDDEN, 2)],
    )

    quantities = {i["variant_id"]: i["quantity"] for i in answer["items"]}
    assert quantities == {GRACE_S: 8, other: 10}  # summed, capped at 10
    assert answer["skipped"] == [
        {"variant_id": UNKNOWN_VARIANT, "reason": "NOT_FOUND"},
        {"variant_id": HIDDEN, "reason": "PRODUCT_UNAVAILABLE"},
    ]
    assert answer["subtotal"] == sum(i["unit_price"] * i["quantity"] for i in answer["items"])
    after = await core.request("GET", "/cart", core.token_for("cus_lan"))
    assert after == {k: v for k, v in answer.items() if k != "skipped"}


async def test_pac20_merge_keeps_out_of_stock_lines_with_their_warning(core) -> None:
    answer = await merge(core, "cus_new", [(SOLD_OUT, 2)])

    [line] = answer["items"]
    assert (line["variant_id"], line["in_stock"], line["available"]) == (SOLD_OUT, False, 0)
    assert answer["skipped"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"lines": [{"variant_id": GRACE_S, "quantity": 0}]},
        {"lines": [{"variant_id": GRACE_S, "quantity": 11}]},
        {"lines": [{"variant_id": "not-a-uuid", "quantity": 1}]},
        {"lines": [{"variant_id": GRACE_S, "quantity": 1}] * 51},
        {"lines": "nope"},
        {},
    ],
)
async def test_pac20_merge_refuses_bad_bodies(core, body) -> None:
    call = core.request("POST", MERGE, core.token_for("cus_new"), body)

    assert await code_of(call) == "VALIDATION_ERROR"
    assert (await core.request("GET", "/cart", core.token_for("cus_new")))["items"] == []


async def test_pac20_merge_is_for_customers(core) -> None:
    assert await code_of(core.request("POST", MERGE, None, {"lines": []})) == "UNAUTHENTICATED"
    staff = core.token_for("staff_hoa")
    assert await code_of(core.request("POST", MERGE, staff, {"lines": []})) == "FORBIDDEN"


# --------------------------------------------------------------------------- FC-06 own orders


# Plan c5 section 2, ADR 0025 D5 (ORD-20: fake parity).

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


async def test_fc06_own_orders_newest_first(core: FakeCoreApiClient) -> None:
    page = await core.request("GET", "/orders?page_size=3", core.token_for("cus_lan"))
    assert set(page) == {"items", "page", "page_size", "total"}  # B5 1-3
    assert [o["code"] for o in page["items"]] == ["2611030001", "2611030002", "2611030003"]
    assert (page["page"], page["page_size"], page["total"]) == (1, 3, 5)
    second = await core.request("GET", "/orders?page_size=3&page=2", core.token_for("cus_lan"))
    assert [o["code"] for o in second["items"]] == ["2611030004", "2611030005"]
    assert second["page"] == 2


async def test_fc06_summary_fields(core: FakeCoreApiClient) -> None:
    page = await core.request("GET", "/orders?status=SHIPPING", core.token_for("cus_lan"))
    [order] = page["items"]
    assert set(order) == SUMMARY_KEYS
    assert set(order["payment"]) == {"method", "status"}  # the summary says no amount
    product = core.store.slugs["lily-mini-dress"]
    assert order["id"] == order_id("2611030004")
    assert (order["subtotal"], order["total"]) == (910_000, 940_000)
    assert order["item_count"] == 1 and order["tracking_no"] == "VD0000000004"
    assert order["thumbnail_url"] in {i["url"] for i in product["images"] if i["color"] == "Kem"}
    assert all(type(order[k]) is int for k in ("subtotal", "total", "item_count"))


async def test_fc06_status_filter(core: FakeCoreApiClient) -> None:
    lan = core.token_for("cus_lan")
    delivered = await core.request("GET", "/orders?status=DELIVERED", lan)
    assert [o["code"] for o in delivered["items"]] == ["2611030005"] and delivered["total"] == 1
    none = await core.request("GET", "/orders?status=RETURNED", lan)
    assert none["items"] == [] and none["total"] == 0
    assert await code_of(core.request("GET", "/orders?status=LOST", lan)) == "VALIDATION_ERROR"


async def test_fc06_a_new_customer_has_no_orders(core: FakeCoreApiClient) -> None:
    page = await core.request("GET", "/orders", core.token_for("cus_new"))
    assert page == {"items": [], "page": 1, "page_size": 20, "total": 0}


async def test_fc06_order_detail_fields(core: FakeCoreApiClient) -> None:
    order = await core.request("GET", "/orders/2611030005", core.token_for("cus_lan"))
    assert set(order) == DETAIL_KEYS
    assert set(order["payment"]) == {"method", "status", "amount", "paid_at"}
    [item] = order["items"]
    assert set(item) == ITEM_KEYS
    assert (item["product_slug"], item["quantity"], item["unit_price"]) == ("grace-top", 2, 370_000)
    assert item["thumbnail_url"] == order["thumbnail_url"]
    assert order["subtotal"] == 740_000 and order["total"] == 740_000 + order["shipping_fee"]
    assert order["payment"]["amount"] == order["total"]
    assert (
        order["payment"]["paid_at"] == order["history"][-1]["created_at"]
    )  # COD, paid on delivery
    assert (order["ward_code"], order["ward_name"]) == ("00004", "Phường Ba Đình")
    assert order["province_name"] == "Thành phố Hà Nội" and order["street"] == "12 Phố Huế"
    assert (order["receiver_name"], order["receiver_phone"]) == ("Nguyễn Thị Lan", "0900000001")


async def test_fc06_history_is_oldest_first_with_b4_keys(core: FakeCoreApiClient) -> None:
    order = await core.request("GET", "/orders/2611030007", core.token_for("cus_mai"))
    assert [h["status"] for h in order["history"]] == [
        "AWAITING_PAYMENT", "AWAITING_CONFIRMATION", "CANCELLED",
    ]  # fmt: skip
    assert all(set(h) == {"status", "created_at", "note"} for h in order["history"])
    stamps = [h["created_at"] for h in order["history"]]
    assert stamps == sorted(stamps) and stamps[0] == order["created_at"]
    assert order["history"][-1]["note"] == "Khách đổi ý, không cần nữa"
    assert order["history"][0]["note"] is None


@pytest.mark.parametrize(
    ("code", "can_cancel"),
    [
        ("2611030001", True),  # AWAITING_PAYMENT
        ("2611030002", True),  # AWAITING_CONFIRMATION
        ("2611030003", False),  # CONFIRMED: UC10 1a, "liên hệ shop"
        ("2611030004", False),  # SHIPPING
        ("2611030005", False),  # DELIVERED
    ],
)
async def test_fc06_can_cancel_is_the_buyer_row(core, code, can_cancel) -> None:
    order = await core.request("GET", f"/orders/{code}", core.token_for("cus_lan"))
    assert order["can_cancel"] is can_cancel


async def test_fc06_ownership_and_roles(core: FakeCoreApiClient) -> None:
    lan = core.token_for("cus_lan")
    assert await code_of(core.request("GET", "/orders/2611030006", lan)) == "NOT_FOUND"
    assert await code_of(core.request("GET", "/orders/2611030010", lan)) == "NOT_FOUND"  # guest
    assert await code_of(core.request("GET", "/orders/2611030001", None)) == "UNAUTHENTICATED"
    staff = core.token_for("staff_hoa")
    assert await code_of(core.request("GET", "/orders", staff)) == "FORBIDDEN"
    assert await code_of(core.request("GET", "/orders/2611030001", staff)) == "FORBIDDEN"


# --------------------------------------------------------------------------- FC-07 admin orders


async def admin_action(core, code: str, action: str, who: str = "staff_hoa", body=None):
    path = f"/admin/orders/{order_id(code)}/{action}"
    return await core.request("POST", path, core.token_for(who), body)


async def test_fc07_filters(core: FakeCoreApiClient) -> None:
    staff = core.token_for("staff_hoa")

    async def codes(query: str) -> list[str]:
        page = await core.request("GET", f"/admin/orders?{query}", staff)
        return [o["code"] for o in page["items"]]

    assert await codes("status=SHIPPING") == ["2611030004"]
    assert await codes("q=0900000099") == ["2611030010", "2611030011"]
    assert await codes("q=cus.mai%40example.com&status=RETURNED") == ["2611030009"]
    assert await codes("from=2026-11-28&to=2026-11-28") == ["2611030010", "2611030001"]


async def test_fc07_guest_cod_needs_the_phone_check(core: FakeCoreApiClient) -> None:
    assert await code_of(admin_action(core, "2611030010", "confirm")) == "PHONE_CHECK_REQUIRED"
    order = await admin_action(core, "2611030010", "confirm", body={"phone_call_checked": True})
    assert order["status"] == "CONFIRMED" and order["phone_call_checked"] is True
    # ADR 0027: the tick is the CONFIRMED row's note, written by the staff member; no flag.
    assert order["history"][-1] | {"created_at": None} == {
        "status": "CONFIRMED",
        "created_at": None,
        "note": "Đã gọi xác nhận khách",
        "actor": {"id": user_id("staff_hoa"), "full_name": "Phạm Thị Hoa", "role": "STAFF"},
    }
    assert "phone_call_checked" not in core.store.orders[9]


async def test_fc07_a_member_order_is_confirmed_without_the_tick(core) -> None:
    order = await admin_action(core, "2611030002", "confirm")
    assert order["phone_call_checked"] is False and order["history"][-1]["note"] is None


# Staff shapes of plan c7 / ADR 0027.
STAFF_DETAIL_KEYS = DETAIL_KEYS | {
    "receiver_name", "receiver_phone", "email", "is_guest", "phone_call_checked", "actions",
}  # fmt: skip
PAYMENT_KEYS = {
    "id", "method", "status", "amount", "paid_at", "gateway_ref", "txn_id", "refund_txn_ref",
    "refunded_at",
}  # fmt: skip


async def test_fc07_the_staff_detail_shape(core: FakeCoreApiClient) -> None:
    staff = core.token_for("staff_hoa")
    order = await core.request("GET", f"/admin/orders/{order_id('2611030003')}", staff)
    assert set(order) == STAFF_DETAIL_KEYS
    assert set(order["payment"]) == PAYMENT_KEYS
    assert (order["payment"]["gateway_ref"], order["payment"]["txn_id"]) == (
        "fake-2611030003",
        "FAKE2611030003",
    )  # a paid VietQR order
    assert all(set(h) == {"status", "created_at", "note", "actor"} for h in order["history"])
    assert [h["actor"] and h["actor"]["role"] for h in order["history"]] == [None, None, "STAFF"]
    # The customer's detail keeps the C5 shape: no actor, four payment fields.
    own = await core.request("GET", "/orders/2611030003", core.token_for("cus_lan"))
    assert set(own["payment"]) == {"method", "status", "amount", "paid_at"}
    assert all(set(h) == {"status", "created_at", "note"} for h in own["history"])


@pytest.mark.parametrize(
    ("code", "who", "actions"),
    [
        ("2611030002", "staff_hoa", ["confirm", "cancel"]),
        ("2611030003", "staff_hoa", ["ship"]),
        ("2611030003", "admin_minh", ["ship", "cancel"]),  # B6 3-3-1: Admin cancels CONFIRMED
        ("2611030004", "staff_hoa", ["deliver", "delivery-failed"]),
        ("2611030004", "admin_minh", ["deliver", "cancel", "delivery-failed"]),
        ("2611030008", "staff_hoa", ["return"]),
        ("2611030001", "staff_hoa", []),  # awaiting payment: the system moves it
        ("2611030005", "admin_minh", []),  # delivered is final
    ],
)
async def test_fc07_actions_follow_the_table_for_the_role(core, code, who, actions) -> None:
    order = await core.request("GET", f"/admin/orders/{order_id(code)}", core.token_for(who))
    assert order["actions"] == actions


@pytest.mark.parametrize(
    ("query", "codes"),
    [
        ("payment_status=REFUND_REQUIRED", ["2611030007", "2611030009"]),
        ("payment_method=VIETQR&status=DELIVERED", ["2611030006"]),
        ("payment_method=COD&payment_status=PAID", ["2611030005", "2611030011"]),
    ],
)
async def test_fc07_payment_filters(core, query, codes) -> None:
    page = await core.request("GET", f"/admin/orders?{query}", core.token_for("staff_hoa"))
    assert [o["code"] for o in page["items"]] == codes


async def test_fc07_delivery_path_collects_cod(core: FakeCoreApiClient) -> None:
    await admin_action(core, "2611030002", "confirm")
    shipped = await admin_action(core, "2611030002", "ship", body={"tracking_no": "VD1"})
    assert (shipped["status"], shipped["tracking_no"]) == ("SHIPPING", "VD1")
    done = await admin_action(core, "2611030002", "deliver")
    assert (done["status"], done["payment"]["status"]) == ("DELIVERED", "PAID")
    # The staff write path appends B4 rows too (ADR 0025 D5): COD is paid when delivered.
    assert [h["status"] for h in done["history"][-3:]] == ["CONFIRMED", "SHIPPING", "DELIVERED"]
    assert set(done["history"][-1]) == {"status", "created_at", "note", "actor"}
    assert done["payment"]["paid_at"] == done["history"][-1]["created_at"]


@pytest.mark.parametrize(
    ("code", "action", "who"),
    [
        ("2611030005", "ship", "staff_hoa"),  # delivered is final
        ("2611030001", "confirm", "staff_hoa"),  # not paid yet
        ("2611030003", "cancel", "staff_hoa"),  # confirmed: admin only
        ("2611030004", "cancel", "staff_hoa"),
    ],
)
async def test_fc07_transitions_outside_the_table_are_rejected(core, code, action, who) -> None:
    call = admin_action(core, code, action, who, {"reason": "x"})
    assert await code_of(call) == "INVALID_TRANSITION"


async def test_fc07_ship_without_a_tracking_number(core: FakeCoreApiClient) -> None:
    """ADR 0027: `tracking_no` is optional on ship (a shop hand-delivering has none)."""
    order = await admin_action(core, "2611030003", "ship", body={})
    assert (order["status"], order["tracking_no"]) == ("SHIPPING", None)


@pytest.mark.parametrize("action", ["cancel", "delivery-failed"])
async def test_fc07_reason_is_required(core, action) -> None:
    code = "2611030002" if action == "cancel" else "2611030004"
    assert await code_of(admin_action(core, code, action)) == "VALIDATION_ERROR"


async def test_fc07_cancelling_a_paid_order_restocks_and_asks_for_a_refund(core) -> None:
    item = core.store.orders[2]["items"][0]  # 2611030003, confirmed and paid
    before = stock(core, item["variant_id"])
    order = await admin_action(core, "2611030003", "cancel", "admin_minh", {"reason": "hết vải"})
    assert order["payment"]["status"] == "REFUND_REQUIRED"
    assert stock(core, item["variant_id"]) == before + item["quantity"]
    assert order["history"][-1]["note"] == "hết vải"  # the reason is the row's `note` (D7)


async def test_fc07_goods_in_transit_are_not_restocked_until_returned(core) -> None:
    item = core.store.orders[3]["items"][0]  # 2611030004, shipping
    before = stock(core, item["variant_id"])
    await admin_action(core, "2611030004", "delivery-failed", body={"reason": "vắng nhà"})
    assert stock(core, item["variant_id"]) == before
    await admin_action(core, "2611030004", "return")
    assert stock(core, item["variant_id"]) == before + item["quantity"]
    # The stock movement is a ledger row with the order and the staff member (B4 4.15).
    query = f"/admin/inventory/ledger?variant_id={item['variant_id']}"
    [row] = (await core.request("GET", query, core.token_for("staff_hoa")))["items"]
    assert (row["delta"], row["reason"]) == (item["quantity"], "RETURNED")
    assert row["order_code"] == "2611030004" and row["sku"]
    assert set(row["actor"]) == {"id", "full_name"}  # LedgerRow of plan C7: no role
    assert row["actor"]["full_name"] == "Phạm Thị Hoa"


async def test_fc07_an_admin_cancelling_goods_in_transit_keeps_the_stock(core) -> None:
    item = core.store.orders[3]["items"][0]  # 2611030004, shipping, COD unpaid
    before = stock(core, item["variant_id"])
    order = await admin_action(core, "2611030004", "cancel", "admin_minh", {"reason": "mất hàng"})
    assert order["status"] == "CANCELLED" and stock(core, item["variant_id"]) == before
    assert order["payment"]["status"] == "UNPAID"  # nothing was paid, nothing to refund


async def test_fc07_returning_a_paid_order_asks_for_a_refund(core) -> None:
    admin = core.token_for("admin_minh")
    # 2611030006: delivered, VietQR paid. Only RETURNED (from DELIVERY_FAILED) refunds; take
    # 2611030008 (delivery failed, COD unpaid) through return first to see the unpaid case.
    unpaid = await admin_action(core, "2611030008", "return")
    assert unpaid["payment"]["status"] == "UNPAID"
    # A paid order to the same place: ship, fail, return.
    core.store.orders[2]["payment"]["status"] = "PAID"  # 2611030003 is confirmed and paid already
    await admin_action(core, "2611030003", "ship", body={"tracking_no": "VD3"})
    await admin_action(core, "2611030003", "delivery-failed", body={"reason": "x"})
    returned = await admin_action(core, "2611030003", "return")
    assert returned["payment"]["status"] == "REFUND_REQUIRED"
    due = await core.request("GET", "/admin/refunds", admin)
    assert "2611030003" in {r["order_code"] for r in due["items"]}


# --------------------------------------------------------------------------- FC-08 stock, reports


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


async def test_fc08_low_stock_uses_the_threshold(core: FakeCoreApiClient) -> None:
    page = await core.request(
        "GET", "/admin/inventory?low_stock=true&page_size=100", core.token_for("staff_hoa")
    )
    stocks = [row["stock"] for row in page["items"]]
    assert stocks == sorted(stocks) and stocks[0] == 0 and max(stocks) <= 3
    assert all(set(row) == STOCK_ROW_KEYS and row["low_stock"] for row in page["items"])
    hidden = [row for row in page["items"] if row["product_slug"] == "ingrid-blazer"]
    assert hidden and hidden[0]["product_status"] == "HIDDEN"
    everything = await core.request(
        "GET", "/admin/inventory?page_size=100", core.token_for("staff_hoa")
    )
    assert everything["total"] == len(core.store.variants)
    assert any(not row["low_stock"] for row in everything["items"])


async def test_fc08_adjustment_moves_the_stock_and_writes_the_ledger(core) -> None:
    staff = core.token_for("staff_hoa")
    before = stock(core, GRACE_S)
    body = {"variant_id": GRACE_S, "delta": 5, "reason": "RECEIVE", "note": "nhập kho đợt 2"}
    row = await core.request("POST", "/admin/inventory/adjustments", staff, body)
    assert set(row) == STOCK_ROW_KEYS and row["stock"] == before + 5 == stock(core, GRACE_S)
    less = {"variant_id": GRACE_S, "delta": -2, "reason": "ADJUST", "note": "hỏng 2 chiếc"}
    down = await core.request("POST", "/admin/inventory/adjustments", staff, less)
    assert down["stock"] == before + 3
    page = await core.request("GET", f"/admin/inventory/ledger?variant_id={GRACE_S}", staff)
    assert [r["delta"] for r in page["items"]] == [-2, 5]  # newest first
    assert all(set(r) == LEDGER_ROW_KEYS for r in page["items"])
    assert (page["items"][1]["reason"], page["items"][1]["note"]) == ("RECEIVE", "nhập kho đợt 2")
    assert page["items"][0]["order_id"] is None
    hoa = core.store.user_by_key("staff_hoa")
    assert page["items"][0]["actor"] == {"id": hoa["id"], "full_name": "Phạm Thị Hoa"}
    assert (await core.request("GET", "/admin/inventory/ledger", staff))["total"] == 2


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (
            {"variant_id": GRACE_S, "delta": -100, "reason": "ADJUST", "note": "x"},
            "INVALID_QUANTITY",
        ),
        ({"variant_id": GRACE_S, "delta": 0, "reason": "ADJUST", "note": "x"}, "VALIDATION_ERROR"),
        # Plan C7 D11: an adjustment says why; a receipt only adds.
        ({"variant_id": GRACE_S, "delta": -1, "reason": "ADJUST"}, "VALIDATION_ERROR"),
        ({"variant_id": GRACE_S, "delta": -1, "reason": "RECEIVE"}, "VALIDATION_ERROR"),
        ({"variant_id": GRACE_S, "delta": 1, "reason": "ORDER_PLACED"}, "VALIDATION_ERROR"),
        ({"variant_id": "not-a-uuid", "delta": 1, "reason": "RECEIVE"}, "VALIDATION_ERROR"),
        ({"variant_id": UNKNOWN_VARIANT, "delta": 1, "reason": "RECEIVE"}, "NOT_FOUND"),
    ],
)
async def test_fc08_adjustment_refusals(core, body, code) -> None:
    staff = core.token_for("staff_hoa")
    before = stock(core, GRACE_S)
    assert await code_of(core.request("POST", "/admin/inventory/adjustments", staff, body)) == code
    assert stock(core, GRACE_S) == before and core.store.ledger == []


async def test_fc08_refunds_due_and_recorded(core: FakeCoreApiClient) -> None:
    admin = core.token_for("admin_minh")
    due = await core.request("GET", "/admin/refunds", admin)
    assert [r["order_code"] for r in due["items"]] == ["2611030007", "2611030009"]  # newest first
    assert all(set(r) == REFUND_ROW_KEYS for r in due["items"])
    assert all(r["status"] == "REFUND_REQUIRED" for r in due["items"])
    [row] = [r for r in due["items"] if r["order_code"] == "2611030007"]
    assert (row["method"], row["amount"]) == ("VIETQR", 645_000)
    assert (row["email"], row["order_status"]) == ("cus.mai@example.com", "CANCELLED")
    assert (row["refund_txn_ref"], row["refunded_at"]) == (None, None)

    body = {"refund_txn_ref": "FT001", "note": "CK"}
    done = await core.request("POST", f"/admin/payments/{row['payment_id']}/refund", admin, body)
    assert (done["status"], done["refund_txn_ref"]) == ("REFUNDED", "FT001")
    assert done["refunded_at"] is not None and done["payment_id"] == row["payment_id"]
    still_due = await core.request("GET", "/admin/refunds", admin)
    assert [r["order_code"] for r in still_due["items"]] == ["2611030009"]
    refunded = await core.request("GET", "/admin/refunds?status=REFUNDED", admin)
    assert [r["order_code"] for r in refunded["items"]] == ["2611030007"]
    detail = await core.request("GET", f"/admin/orders/{order_id('2611030007')}", admin)
    assert detail["payment"]["status"] == "REFUNDED"
    assert detail["payment"]["refund_txn_ref"] == "FT001"


async def test_fc08_refund_refusals(core: FakeCoreApiClient) -> None:
    admin, staff = core.token_for("admin_minh"), core.token_for("staff_hoa")
    paid = core.store.orders[5]["payment"]["id"]  # 2611030006, delivered and paid: nothing due
    due = core.store.orders[6]["payment"]["id"]  # 2611030007
    ref = {"refund_txn_ref": "x"}

    async def refund(payment_id: str, token: str, body: dict) -> str:
        call = core.request("POST", f"/admin/payments/{payment_id}/refund", token, body)
        return await code_of(call)

    assert await refund(paid, admin, ref) == "INVALID_TRANSITION"
    assert await refund(due, admin, {}) == "VALIDATION_ERROR"
    assert await refund(UNKNOWN_VARIANT, admin, ref) == "NOT_FOUND"
    assert await refund(due, staff, ref) == "FORBIDDEN"
    assert await code_of(core.request("GET", "/admin/refunds", staff)) == "FORBIDDEN"
    bad = core.request("GET", "/admin/refunds?status=PAID", admin)
    assert await code_of(bad) == "VALIDATION_ERROR"


async def test_fc08_report_counts_delivered_revenue(core: FakeCoreApiClient) -> None:
    report = await core.request(
        "GET",
        "/admin/reports/summary?from=2026-11-01&to=2026-11-30",
        core.token_for("admin_minh"),
    )
    delivered = [o for o in core.store.orders if o["status"] == "DELIVERED"]
    expected = sum(
        sum(i["unit_price"] * i["quantity"] for i in o["items"]) + o["shipping_fee"]
        for o in delivered
    )
    assert report["revenue"] == expected
    assert report["orders_by_status"]["DELIVERED"] == len(delivered)
    assert (report["order_count"], report["delivered_count"]) == (11, 3)
    assert report["aov"] == round(expected / 3)
    grace = core.store.slugs["grace-top"]
    best = {
        "product_id": grace["id"],
        "slug": "grace-top",
        "product_name": "Grace Top",
        "quantity": 5,
        "revenue": 5 * 370_000,
    }
    assert report["top_products"][0] == best and len(report["top_products"]) <= 10
    assert set(report) == {
        "from", "to", "revenue", "order_count", "delivered_count", "aov", "orders_by_status",
        "revenue_by_day", "top_products", "ai", "tryon_conversion",
    }  # fmt: skip
    assert (report["ai"], report["tryon_conversion"]) == (None, None)
    days = report["revenue_by_day"]
    assert len(days) == 30 and [d["date"] for d in days][:2] == ["2026-11-01", "2026-11-02"]
    assert all(set(d) == {"date", "revenue", "orders"} for d in days)
    assert sum(d["orders"] for d in days) == 11 and sum(d["revenue"] for d in days) == expected
    nov_10 = next(d for d in days if d["date"] == "2026-11-10")  # 2611030005, delivered
    assert (nov_10["orders"], nov_10["revenue"]) == (1, 770_000)


async def test_fc08_report_without_delivered_orders_has_no_aov(core) -> None:
    report = await core.request(
        "GET", "/admin/reports/summary?from=2026-12-01&to=2026-12-02", core.token_for("admin_minh")
    )
    assert (report["revenue"], report["order_count"], report["aov"]) == (0, 0, None)
    assert report["top_products"] == [] and report["orders_by_status"] == {}
    assert [d["date"] for d in report["revenue_by_day"]] == ["2026-12-01", "2026-12-02"]


@pytest.mark.parametrize(
    "query",
    ["", "from=2026-11-30&to=2026-11-01", "from=x&to=y", "from=2025-01-01&to=2026-01-02"],  # 367 d
)
async def test_fc08_report_range_is_validated(core, query) -> None:
    call = core.request("GET", f"/admin/reports/summary?{query}", core.token_for("admin_minh"))
    assert await code_of(call) == "VALIDATION_ERROR"


# --------------------------------------------------------------------------- FC-09 internal


async def test_fc09_variants_carry_the_try_on_fields(core: FakeCoreApiClient) -> None:
    bag = variant_id("birdie-bag", "Hồng", "Freesize")
    ids = f"{GRACE_S},{bag},{UNKNOWN_VARIANT}"
    items = (await core.internal("/internal/v1/variants", {"ids": ids}))["items"]
    top, accessory = items
    assert set(top) == {
        "variant_id", "product_id", "product_name", "slot", "color", "size", "effective_price",
        "in_stock", "published", "try_on_enabled", "tryon_image_url",
    }  # fmt: skip
    assert top["slot"] == "TOP" and top["tryon_image_url"].endswith("1.webp")
    assert accessory["try_on_enabled"] is False and accessory["tryon_image_url"] is None


async def test_fc09_variants_answer_each_id_once_in_request_order(core) -> None:
    bag = variant_id("birdie-bag", "Hồng", "Freesize")
    ids = f"{bag},{GRACE_S},{bag},{GRACE_S.upper()}"
    items = (await core.internal("/internal/v1/variants", {"ids": ids}))["items"]
    assert [i["variant_id"] for i in items] == [bag, GRACE_S]


@pytest.mark.parametrize(
    "ids",
    ["missing", f"{GRACE_S},123", ",".join([GRACE_S] * 31)],
    ids=["not-a-uuid", "one-bad-among-good", "31-ids"],
)
async def test_fc09_variants_refuse_bad_ids(core: FakeCoreApiClient, ids: str) -> None:
    call = core.internal("/internal/v1/variants", {"ids": ids})
    assert await code_of(call) == "VALIDATION_ERROR"


async def test_fc09_settings_use_the_b5_keys(core: FakeCoreApiClient) -> None:
    settings = (await core.internal("/internal/v1/settings", {}))["settings"]
    assert settings["tryon.daily_image_quota"] == 5
    assert settings["webcam.budget_seconds"] == 250
    assert settings["chat.action_ttl_minutes"] == 10
