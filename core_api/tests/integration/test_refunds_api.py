"""STF-06: refunds (B5 3-4; UC23.2): the list of payments to refund, recording the refund, the
REFUNDED mail, and who may do it."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from tests.integration.accounts import code
from tests.integration.orders import GUEST, KEM_S, Checkout

from core_api.core.jobs import RedisPubSubNotifier

pytestmark = pytest.mark.integration

REFUNDS = "/api/v1/admin/refunds"


async def refund_required(checkout: Checkout, admin: dict[str, str], **options) -> dict:
    """A paid VietQR order the Admin cancels: its payment waits for the refund."""
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR", **options)
    assert (await checkout.pay(placed["order"]["code"])).json()["outcome"] == "PAID"
    cancelled = await checkout.act(placed["order"]["id"], "cancel", admin, {"reason": "Hết hàng"})
    assert cancelled.status_code == 200, cancelled.text
    return cancelled.json()


async def test_stf06_the_refund_list_and_the_recorded_refund(checkout: Checkout) -> None:
    admin = await checkout.admin()
    order = await refund_required(checkout, admin)
    listed = await checkout.client.get(REFUNDS, headers=admin)

    assert listed.status_code == 200, listed.text
    page = listed.json()
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 1)
    [row] = page["items"]
    assert row == {
        "payment_id": row["payment_id"],
        "order_id": order["id"],
        "order_code": order["code"],
        "method": "VIETQR",
        "status": "REFUND_REQUIRED",
        "amount": 318_000,
        "paid_at": row["paid_at"],
        "email": GUEST,
        "receiver_name": "Nguyễn An",
        "order_status": "CANCELLED",
        "refund_txn_ref": None,
        "refunded_at": None,
    }
    assert uuid.UUID(row["payment_id"]) and row["paid_at"].endswith("Z")
    updates = RedisPubSubNotifier(checkout.shop.redis, tick_seconds=5).subscribe(
        f"mirra:payment:{order['code']}"
    )
    assert await anext(updates) == {}

    refunded = await checkout.client.post(
        f"/api/v1/admin/payments/{row['payment_id']}/refund",
        headers=admin,
        json={"refund_txn_ref": "FT-BACK-1", "note": "Chuyển khoản MB"},
    )

    assert refunded.status_code == 200, refunded.text
    body = refunded.json()
    assert (body["status"], body["refund_txn_ref"]) == ("REFUNDED", "FT-BACK-1")
    assert body["refunded_at"].endswith("Z")
    assert (await checkout.payment_row(order["code"]))[0] == "REFUNDED"
    assert (await checkout.client.get(REFUNDS, headers=admin)).json()["total"] == 0
    done = (await checkout.client.get(REFUNDS, headers=admin, params={"status": "REFUNDED"})).json()
    assert [r["payment_id"] for r in done["items"]] == [row["payment_id"]]
    assert code(await checkout.client.get(REFUNDS, headers=admin, params={"status": "PAID"})) == (
        422,
        "VALIDATION_ERROR",
    )
    [mail] = await checkout.mails("REFUNDED")
    assert mail["to"] == GUEST
    assert mail["params"] == {
        "name": "Nguyễn An",
        "code": order["code"],
        "link": f"http://localhost:3000/orders/{order['code']}",
        "amount": 318_000,
        "refund_txn_ref": "FT-BACK-1",
        "note": "Chuyển khoản MB",
    }
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "REFUNDED", "order_status": "CANCELLED"}
    await updates.aclose()
    detail = (await checkout.admin_order(order["id"], admin)).json()
    assert (detail["payment"]["status"], detail["payment"]["refund_txn_ref"]) == (
        "REFUNDED",
        "FT-BACK-1",
    )


async def test_stf06_a_refund_is_recorded_once_and_only_when_required(checkout: Checkout) -> None:
    admin = await checkout.admin()
    order = await refund_required(checkout, admin)
    [row] = (await checkout.client.get(REFUNDS, headers=admin)).json()["items"]
    unpaid = await checkout.placed([(KEM_S, 1)], email="cod@example.com")
    [(unpaid_payment,)] = await checkout.shop.sql(
        "SELECT p.id FROM core.payments p JOIN core.orders o ON o.id = p.order_id "
        "WHERE o.code = :c",
        c=unpaid["order"]["code"],
    )

    first = await checkout.client.post(
        f"/api/v1/admin/payments/{row['payment_id']}/refund",
        headers=admin,
        json={"refund_txn_ref": "R1"},
    )
    again = await checkout.client.post(
        f"/api/v1/admin/payments/{row['payment_id']}/refund",
        headers=admin,
        json={"refund_txn_ref": "R2"},
    )
    not_required = await checkout.client.post(
        f"/api/v1/admin/payments/{unpaid_payment}/refund",
        headers=admin,
        json={"refund_txn_ref": "R3"},
    )
    missing = await checkout.client.post(
        f"/api/v1/admin/payments/{uuid.uuid4()}/refund",
        headers=admin,
        json={"refund_txn_ref": "R4"},
    )
    blank = await checkout.client.post(
        f"/api/v1/admin/payments/{row['payment_id']}/refund",
        headers=admin,
        json={"refund_txn_ref": " "},
    )

    assert first.status_code == 200
    assert code(again) == (409, "INVALID_TRANSITION")
    assert code(not_required) == (409, "INVALID_TRANSITION")
    assert code(missing) == (404, "NOT_FOUND")
    assert code(blank) == (422, "VALIDATION_ERROR")
    assert (await checkout.payment_row(order["code"]))[0] == "REFUNDED"
    assert len(await checkout.mails("REFUNDED")) == 1


async def test_stf06_refunds_are_the_admins_business(checkout: Checkout) -> None:
    admin, staff = await checkout.admin(), await checkout.staff()
    order = await refund_required(checkout, admin)
    [row] = (await checkout.client.get(REFUNDS, headers=admin)).json()["items"]

    for headers, expected in (
        (staff, (403, "FORBIDDEN")),
        (checkout.headers, (403, "FORBIDDEN")),
        ({}, (401, "UNAUTHENTICATED")),
    ):
        assert code(await checkout.client.get(REFUNDS, headers=headers)) == expected
        refund = await checkout.client.post(
            f"/api/v1/admin/payments/{row['payment_id']}/refund",
            headers=headers,
            json={"refund_txn_ref": "R"},
        )
        assert code(refund) == expected
    assert (await checkout.payment_row(order["code"]))[0] == "REFUND_REQUIRED"


async def test_stf06_the_list_pages_the_longest_waiting_first(checkout: Checkout) -> None:
    admin = await checkout.admin()
    first = await refund_required(checkout, admin, email="a@example.com")
    second = await refund_required(checkout, admin, email="b@example.com")
    await checkout.shop.sql(
        "UPDATE core.payments p SET paid_at = paid_at - interval '1 day' FROM core.orders o "
        "WHERE o.id = p.order_id AND o.code = :c",
        c=second["code"],
    )

    page1 = (await checkout.client.get(REFUNDS, headers=admin, params={"page_size": 1})).json()
    page2 = (
        await checkout.client.get(REFUNDS, headers=admin, params={"page": 2, "page_size": 1})
    ).json()

    assert ([r["order_code"] for r in page1["items"]], page1["total"]) == ([second["code"]], 2)
    assert [r["order_code"] for r in page2["items"]] == [first["code"]]
    assert (page2["page"], page2["page_size"]) == (2, 1)
