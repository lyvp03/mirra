"""STF-01..STF-05: /admin/orders (B5 3-3; UC20, UC23.1): the STAFF and ADMIN rows of B6 3-3-1
through the API, the input rules of each action, the roles, search and paging, and a staff
cancel racing the payOS webhook."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from itertools import product

import pytest
from tests.integration.accounts import code
from tests.integration.orders import ADDRESS, BAG, DEN_S, GUEST, KEM_S, NEAR, Checkout
from tests.integration.test_catalog_api import MEDIA

from core_api.core.jobs import RedisPubSubNotifier
from core_api.domain.orders import NOTE_PHONE_CHECKED, OrderStatus

pytestmark = pytest.mark.integration
VIETNAM = timezone(timedelta(hours=7))

ACTIONS = ("confirm", "ship", "deliver", "cancel", "delivery-failed", "return")
TARGET = {
    "confirm": "CONFIRMED",
    "ship": "SHIPPING",
    "deliver": "DELIVERED",
    "cancel": "CANCELLED",
    "delivery-failed": "DELIVERY_FAILED",
    "return": "RETURNED",
}
# The STAFF/ADMIN rows of B6 3-3-1 as (from, action, role).
ALLOWED = {
    ("AWAITING_CONFIRMATION", "confirm", "STAFF"),
    ("AWAITING_CONFIRMATION", "confirm", "ADMIN"),
    ("AWAITING_CONFIRMATION", "cancel", "STAFF"),
    ("AWAITING_CONFIRMATION", "cancel", "ADMIN"),
    ("CONFIRMED", "ship", "STAFF"),
    ("CONFIRMED", "ship", "ADMIN"),
    ("CONFIRMED", "cancel", "ADMIN"),
    ("SHIPPING", "deliver", "STAFF"),
    ("SHIPPING", "deliver", "ADMIN"),
    ("SHIPPING", "cancel", "ADMIN"),
    ("SHIPPING", "delivery-failed", "STAFF"),
    ("SHIPPING", "delivery-failed", "ADMIN"),
    ("DELIVERY_FAILED", "return", "STAFF"),
    ("DELIVERY_FAILED", "return", "ADMIN"),
}
FULL_BODY = {"tracking_no": "GHN123", "reason": "Khách đổi ý", "phone_call_checked": True}


async def cod_order(checkout: Checkout, status: str | None = None, **options) -> dict:
    placed = await checkout.placed([(KEM_S, 1)], **options)
    if status is not None:
        await checkout.set_status(placed["order"]["code"], status)
    return placed["order"]


async def paid_vietqr(checkout: Checkout, status: str = "AWAITING_CONFIRMATION", **options) -> dict:
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR", **options)
    assert (await checkout.pay(placed["order"]["code"])).json()["outcome"] == "PAID"
    if status != "AWAITING_CONFIRMATION":
        await checkout.set_status(placed["order"]["code"], status)
    return placed["order"]


async def listen(checkout: Checkout, code_: str):
    updates = RedisPubSubNotifier(checkout.shop.redis, tick_seconds=5).subscribe(
        f"mirra:payment:{code_}"
    )
    assert await anext(updates) == {}
    return updates


# --------------------------------------------------------------------------- STF-01 the table


async def test_stf01_every_from_action_role_triple_follows_the_table(checkout: Checkout) -> None:
    roles = {"STAFF": await checkout.staff(), "ADMIN": await checkout.admin()}
    await checkout.shop.sql(
        "UPDATE core.product_variants SET stock = 1000 WHERE id = :id", id=KEM_S
    )  # 96 orders of one unit
    allowed: set[tuple[str, str, str]] = set()
    refused: dict[tuple[str, str, str], tuple[int, str]] = {}
    for status, action, role in product([s.value for s in OrderStatus], ACTIONS, roles):
        order = await cod_order(checkout, status, email=f"{uuid.uuid4().hex[:8]}@example.com")
        response = await checkout.act(order["id"], action, roles[role], FULL_BODY)
        if response.status_code == 200:
            allowed.add((status, action, role))
            assert response.json()["status"] == TARGET[action], (status, action, role)
        else:
            refused[(status, action, role)] = code(response)
    assert allowed == ALLOWED
    assert set(refused.values()) == {(409, "INVALID_TRANSITION")}


async def test_stf01_a_full_cod_life_through_the_api(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout)  # a guest's COD order: BR13 applies
    oid = order["id"]
    updates = await listen(checkout, order["code"])

    confirmed = await checkout.act(oid, "confirm", staff, {"phone_call_checked": True})
    shipped = await checkout.act(oid, "ship", staff, {"tracking_no": "GHN123"})
    delivered = await checkout.act(oid, "deliver", staff, {})

    assert (confirmed.status_code, shipped.status_code, delivered.status_code) == (200, 200, 200)
    body = delivered.json()
    assert (body["status"], body["tracking_no"], body["phone_call_checked"]) == (
        "DELIVERED",
        "GHN123",
        True,
    )
    assert (body["payment"]["status"], body["payment"]["method"]) == ("PAID", "COD")  # COD_PAID
    assert body["payment"]["paid_at"] and body["payment"]["txn_id"] is None
    assert [(h["status"], h["note"]) for h in body["history"]] == [
        ("AWAITING_CONFIRMATION", None),
        ("CONFIRMED", NOTE_PHONE_CHECKED),
        ("SHIPPING", None),
        ("DELIVERED", None),
    ]
    staff_rows = [h["actor"] for h in body["history"] if h["actor"] is not None]
    assert len(staff_rows) == 3
    assert {(a["full_name"], a["role"]) for a in staff_rows} == {("Nguyễn Lan", "STAFF")}
    assert body["actions"] == []  # DELIVERED: nothing left to do
    mails = await checkout.mails("ORDER_STATUS_CHANGED")
    assert [(m["params"]["status_label"], m["params"]["tracking_no"]) for m in mails] == [
        ("Đã xác nhận", None),
        ("Đang giao", "GHN123"),
        ("Đã giao", None),
    ]
    assert mails[0]["to"] == GUEST and mails[0]["params"]["link"].endswith(
        f"/orders/{order['code']}"
    )
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "PAID", "order_status": "DELIVERED"}
    await updates.aclose()
    assert await checkout.stock(KEM_S) == 4  # delivered: the unit is gone for good


# --------------------------------------------------------------------------- STF-02 input rules


async def test_stf02_a_guest_cod_confirm_needs_the_phone_call(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout)

    without = await checkout.act(order["id"], "confirm", staff, {})
    false = await checkout.act(order["id"], "confirm", staff, {"phone_call_checked": False})
    with_call = await checkout.act(order["id"], "confirm", staff, {"phone_call_checked": True})

    assert code(without) == code(false) == (409, "PHONE_CHECK_REQUIRED")  # BR13
    assert with_call.status_code == 200 and with_call.json()["phone_call_checked"] is True
    listed = (await checkout.admin_orders(staff, q=order["code"])).json()["items"]
    assert listed[0]["phone_call_checked"] is True and listed[0]["is_guest"] is True


async def test_stf02_other_confirms_need_no_call(checkout: Checkout) -> None:
    staff = await checkout.staff()
    mine = await cod_order(checkout, email=None, headers=checkout.headers)
    paid = await paid_vietqr(checkout, email="qr@example.com")

    customer_cod = await checkout.act(mine["id"], "confirm", staff, {})
    guest_vietqr = await checkout.act(paid["id"], "confirm", staff, None)

    assert customer_cod.status_code == 200 and customer_cod.json()["phone_call_checked"] is False
    assert customer_cod.json()["history"][-1]["note"] is None
    assert guest_vietqr.status_code == 200 and guest_vietqr.json()["is_guest"] is True


async def test_stf02_a_tracking_number_is_optional_when_shipping(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout, "CONFIRMED")

    response = await checkout.act(order["id"], "ship", staff, {})  # plan C7 D3

    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["tracking_no"]) == ("SHIPPING", None)
    [mail] = await checkout.mails("ORDER_STATUS_CHANGED")
    assert (mail["params"]["status_label"], mail["params"]["tracking_no"]) == ("Đang giao", None)


@pytest.mark.parametrize(
    ("status", "action", "body", "field"),
    [
        ("CONFIRMED", "ship", {"tracking_no": "  "}, "tracking_no"),
        ("CONFIRMED", "ship", {"tracking_no": "x" * 51}, "tracking_no"),
        ("AWAITING_CONFIRMATION", "cancel", {}, "reason"),
        ("SHIPPING", "delivery-failed", {"reason": ""}, "reason"),
        ("SHIPPING", "delivery-failed", {"reason": "x" * 256}, "reason"),
    ],
)
async def test_stf02_ship_cancel_and_failure_need_their_field(
    checkout: Checkout, status: str, action: str, body: dict, field: str
) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout, status)

    response = await checkout.act(order["id"], action, staff, body)

    assert code(response) == (422, "VALIDATION_ERROR"), response.text
    assert any(field in e["field"] for e in response.json()["errors"])
    assert await checkout.status(order["code"]) == status


async def test_stf02_unknown_order_or_action(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout)

    missing = await checkout.act(str(uuid.uuid4()), "confirm", staff, {"phone_call_checked": True})
    unknown = await checkout.act(order["id"], "approve", staff, {})
    detail = await checkout.admin_order(str(uuid.uuid4()), staff)

    assert code(missing) == (404, "NOT_FOUND")
    assert code(unknown) == (422, "VALIDATION_ERROR")
    assert code(detail) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- STF-03 effects


async def test_stf03_a_staff_cancel_gives_the_stock_back_and_mails_the_reason(
    checkout: Checkout,
) -> None:
    staff = await checkout.staff()
    order = await cod_order(checkout)
    [(staff_id,)] = await checkout.shop.sql(
        "SELECT id FROM core.users WHERE email = 'staff@example.com'"
    )

    response = await checkout.act(order["id"], "cancel", staff, {"reason": "Hết hàng"})

    assert response.status_code == 200, response.text
    assert await checkout.stock(KEM_S) == 5
    assert await checkout.ledger(KEM_S) == [
        (1, "ORDER_CANCELLED", uuid.UUID(order["id"]), staff_id),
        (-1, "ORDER_PLACED", uuid.UUID(order["id"]), None),
    ]
    assert await checkout.history(order["code"]) == [
        ("AWAITING_CONFIRMATION", None),
        ("CANCELLED", "Hết hàng"),
    ]
    [mail] = await checkout.mails("ORDER_CANCELLED")
    assert (mail["to"], mail["params"]["reason"]) == (GUEST, "Hết hàng")
    assert response.json()["payment"]["status"] == "UNPAID"  # COD: nothing to refund


async def test_stf03_only_an_admin_cancels_a_confirmed_or_shipping_order(
    checkout: Checkout,
) -> None:
    staff, admin = await checkout.staff(), await checkout.admin()
    confirmed = await paid_vietqr(checkout, "CONFIRMED")
    shipping = await paid_vietqr(checkout, "SHIPPING", email="s@example.com")
    assert await checkout.stock(KEM_S) == 3
    updates = await listen(checkout, confirmed["code"])

    refused = await checkout.act(confirmed["id"], "cancel", staff, {"reason": "x"})
    warehouse = await checkout.act(confirmed["id"], "cancel", admin, {"reason": "Khách đổi ý"})
    on_the_road = await checkout.act(shipping["id"], "cancel", admin, {"reason": "Thất lạc"})

    assert code(refused) == (409, "INVALID_TRANSITION")
    assert warehouse.status_code == on_the_road.status_code == 200
    assert warehouse.json()["payment"]["status"] == "REFUND_REQUIRED"  # paid: UC23.1 step 3
    assert on_the_road.json()["payment"]["status"] == "REFUND_REQUIRED"
    # Goods in the warehouse come back; goods on the road do not (B6 8).
    assert await checkout.stock(KEM_S) == 4
    rows = await checkout.shop.sql(
        "SELECT o.code, l.delta, l.reason FROM core.inventory_ledger l "
        "JOIN core.orders o ON o.id = l.order_id WHERE l.reason = 'ORDER_CANCELLED'"
    )
    assert rows == [(confirmed["code"], 1, "ORDER_CANCELLED")]
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "REFUND_REQUIRED", "order_status": "CANCELLED"}
    await updates.aclose()
    assert len(await checkout.mails("ORDER_CANCELLED")) == 2


async def test_stf03_delivery_failed_then_returned_gives_the_stock_back(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await paid_vietqr(checkout, "SHIPPING")
    assert await checkout.stock(KEM_S) == 4

    failed = await checkout.act(
        order["id"], "delivery-failed", staff, {"reason": "Không gặp khách"}
    )
    returned = await checkout.act(order["id"], "return", staff, {})

    assert failed.status_code == 200 and failed.json()["payment"]["status"] == "PAID"
    assert returned.status_code == 200
    assert returned.json()["payment"]["status"] == "REFUND_REQUIRED"  # BR09
    assert await checkout.stock(KEM_S) == 5
    assert [(r[0], r[1]) for r in await checkout.ledger(KEM_S)] == [
        (-1, "ORDER_PLACED"),
        (1, "RETURNED"),
    ]
    assert [h["note"] for h in returned.json()["history"]][-2:] == ["Không gặp khách", None]
    labels = [m["params"]["status_label"] for m in await checkout.mails("ORDER_STATUS_CHANGED")]
    assert labels[-2:] == ["Giao thất bại", "Đã hoàn hàng"]
    assert (await checkout.mails("ORDER_STATUS_CHANGED"))[-2]["params"]["note"] == "Không gặp khách"


async def test_stf03_delivering_a_paid_vietqr_order_changes_no_payment(checkout: Checkout) -> None:
    staff = await checkout.staff()
    order = await paid_vietqr(checkout, "SHIPPING")
    before = await checkout.payment_row(order["code"])

    response = await checkout.act(order["id"], "deliver", staff, {})

    assert response.status_code == 200 and response.json()["status"] == "DELIVERED"
    assert await checkout.payment_row(order["code"]) == before


# --------------------------------------------------------------------------- STF-04 roles, search


async def test_stf04_customers_and_guests_are_refused(checkout: Checkout) -> None:
    order = await cod_order(checkout)

    for headers, expected in (
        (checkout.headers, (403, "FORBIDDEN")),
        ({}, (401, "UNAUTHENTICATED")),
    ):
        assert code(await checkout.admin_orders(headers)) == expected
        assert code(await checkout.admin_order(order["id"], headers)) == expected
        assert code(await checkout.act(order["id"], "confirm", headers, {})) == expected


async def test_stf04_search_filters_and_pages(checkout: Checkout) -> None:
    staff = await checkout.staff()
    a = await cod_order(checkout, email="ANNA@example.com")
    b = await cod_order(
        checkout, email="bob@example.com", address={**ADDRESS, "receiver_phone": "0987654321"}
    )
    c = await cod_order(checkout, email=None, headers=checkout.headers)  # lan@example.com
    assert (await checkout.act(b["id"], "cancel", staff, {"reason": "x"})).status_code == 200

    async def codes(**params) -> list[str]:
        response = await checkout.admin_orders(staff, **params)
        assert response.status_code == 200, response.text
        return [o["code"] for o in response.json()["items"]]

    assert await codes() == [c["code"], b["code"], a["code"]]  # newest first
    assert await codes(status="CANCELLED") == [b["code"]]
    assert await codes(q=a["code"][:8]) == [c["code"], b["code"], a["code"]]  # today's prefix
    assert await codes(q=a["code"]) == [a["code"]]
    assert await codes(q="0987") == [b["code"]]  # phone by prefix
    assert await codes(q="7654321") == []
    assert await codes(q="ANNA@example.com") == [a["code"]]  # guest e-mail, exact, any case
    assert await codes(q="anna@") == []
    assert await codes(q="lan@example.com") == [c["code"]]  # the account's e-mail
    assert await codes(q="%") == []  # a wildcard is a character
    assert await codes(payment_method="COD") == [c["code"], b["code"], a["code"]]
    assert await codes(payment_method="VIETQR") == []
    assert await codes(payment_status="UNPAID", status="CANCELLED") == [b["code"]]
    today = datetime.now(VIETNAM).date().isoformat()  # Vietnam days (plan C7)
    assert len(await codes(**{"from": today, "to": today})) == 3
    assert await codes(**{"to": "2020-01-01"}) == []
    page = (await checkout.admin_orders(staff, page=2, page_size=2)).json()
    assert ([o["code"] for o in page["items"]], page["page"], page["page_size"], page["total"]) == (
        [a["code"]],
        2,
        2,
        3,
    )
    assert code(await checkout.admin_orders(staff, status="PAID")) == (422, "VALIDATION_ERROR")


async def test_stf04_the_summary_and_detail_shapes(checkout: Checkout) -> None:
    staff = await checkout.staff()
    placed = await checkout.placed([(KEM_S, 2), (BAG, 1)], method="VIETQR")
    await checkout.pay(placed["order"]["code"], reference="FT-C7")

    [summary] = (await checkout.admin_orders(staff)).json()["items"]
    detail = (await checkout.admin_order(placed["order"]["id"], staff)).json()

    assert summary == {
        "id": placed["order"]["id"],
        "code": placed["order"]["code"],
        "status": "AWAITING_CONFIRMATION",
        "created_at": summary["created_at"],
        "subtotal": 1_100_000,
        "total": 1_100_000,
        "item_count": 3,
        "thumbnail_url": f"{MEDIA}/lily-top/1.webp",
        "payment": {"method": "VIETQR", "status": "PAID"},
        "tracking_no": None,
        "receiver_name": "Nguyễn An",
        "receiver_phone": "0912345678",
        "email": GUEST,
        "is_guest": True,
        "phone_call_checked": False,
    }
    assert {k: detail[k] for k in summary if k != "payment"} == {
        k: v for k, v in summary.items() if k != "payment"
    }  # the detail widens `payment`
    assert detail["payment"] == {
        "id": detail["payment"]["id"],
        "method": "VIETQR",
        "status": "PAID",
        "amount": 1_100_000,
        "paid_at": detail["payment"]["paid_at"],
        "gateway_ref": f"fake-{placed['order']['code']}",
        "txn_id": "FT-C7",
        "refund_txn_ref": None,
        "refunded_at": None,
    }
    assert uuid.UUID(detail["payment"]["id"])
    assert detail["payment"]["paid_at"].endswith("Z")
    assert [i["product_slug"] for i in detail["items"]] == ["lily-top", "nora-bag"]
    assert (detail["ward_code"], detail["ward_name"], detail["can_cancel"]) == (
        NEAR,
        "Phường Gần",
        True,
    )
    assert detail["history"] == [
        {
            "status": "AWAITING_PAYMENT",
            "created_at": detail["history"][0]["created_at"],
            "note": None,
            "actor": None,
        },
        {
            "status": "AWAITING_CONFIRMATION",
            "created_at": detail["history"][1]["created_at"],
            "note": None,
            "actor": None,
        },
    ]
    assert detail["actions"] == ["confirm", "cancel"]  # STAFF on AWAITING_CONFIRMATION
    admin = await checkout.admin()
    confirmed = await checkout.act(placed["order"]["id"], "confirm", admin, {})
    assert confirmed.json()["actions"] == ["ship", "cancel"]  # ADMIN on CONFIRMED
    assert (await checkout.admin_order(placed["order"]["id"], staff)).json()["actions"] == ["ship"]
    assert confirmed.json()["history"][-1]["actor"] == {
        "id": confirmed.json()["history"][-1]["actor"]["id"],
        "full_name": "Nguyễn Lan",
        "role": "ADMIN",
    }


# --------------------------------------------------------------------------- STF-05 race


@pytest.mark.parametrize("attempt", range(3))
async def test_stf05_a_staff_cancel_racing_the_webhook_ends_consistent(
    checkout: Checkout, attempt: int
) -> None:
    staff = await checkout.staff()
    placed = await checkout.placed([(DEN_S, 1)], method="VIETQR")
    order, code_ = placed["order"], placed["order"]["code"]
    body = await checkout.fake.pay(int(code_), 318_000, f"FT-RACE{attempt}")

    webhook, cancel = await asyncio.gather(
        checkout.webhook(body), checkout.act(order["id"], "cancel", staff, {"reason": "Hết hàng"})
    )

    assert webhook.status_code == 200 and webhook.json()["outcome"] == "PAID"
    status, payment, stock = (
        await checkout.status(code_),
        (await checkout.payment_row(code_))[0],
        await checkout.stock(DEN_S),
    )
    if cancel.status_code == 200:  # the payment landed first, then the staff cancelled it
        assert (status, payment, stock) == ("CANCELLED", "REFUND_REQUIRED", 2)
    else:  # the staff clicked while the order still waited for its payment
        assert code(cancel) == (409, "INVALID_TRANSITION")
        assert (status, payment, stock) == ("AWAITING_CONFIRMATION", "PAID", 1)
    assert (await checkout.payment_row(code_))[1] == f"FT-RACE{attempt}"
