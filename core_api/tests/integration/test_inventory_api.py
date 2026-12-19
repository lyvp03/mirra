"""STF-07: /admin/inventory (B5 3-3; UC19; plan C7): the stock list with its low-stock flag,
receipts and adjustments through StockPolicy with their ledger rows, the paged ledger of a
variant and of all, the roles."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from tests.integration.accounts import code
from tests.integration.orders import BAG, DEN_S, KEM_M, KEM_S, PANTS, SECRET, Checkout

pytestmark = pytest.mark.integration

INVENTORY = "/api/v1/admin/inventory"
VIETNAM = timezone(timedelta(hours=7))


async def adjust(checkout: Checkout, headers, **body):
    return await checkout.client.post(f"{INVENTORY}/adjustments", headers=headers, json=body)


async def ledger_of(checkout: Checkout, headers, **params):
    return await checkout.client.get(f"{INVENTORY}/ledger", headers=headers, params=params)


async def test_stf07_the_stock_list_is_lowest_first_with_the_flag(checkout: Checkout) -> None:
    staff = await checkout.staff()

    response = await checkout.client.get(INVENTORY, headers=staff)

    assert response.status_code == 200, response.text
    page = response.json()
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 6)  # a B5 1-3 page
    assert [(r["sku"], r["stock"], r["low_stock"]) for r in page["items"]] == [
        ("lily-top-0", 0, True),
        ("mia-pants-0", 0, True),
        ("lily-top-2", 2, True),
        ("lily-top-1", 5, False),
        ("secret-top-0", 9, False),  # hidden products are stocked too
        ("nora-bag-0", 10, False),
    ]
    assert page["items"][0] == {
        "variant_id": str(KEM_M),
        "sku": "lily-top-0",
        "product_name": "Lily Top",
        "color": "Kem",
        "size": "M",
        "stock": 0,
        "product_id": page["items"][0]["product_id"],
        "product_slug": "lily-top",
        "low_stock": True,
        "product_status": "PUBLISHED",
    }
    assert [r["product_status"] for r in page["items"] if r["sku"] == "secret-top-0"] == ["HIDDEN"]


async def test_stf07_low_stock_search_category_and_pages(checkout: Checkout) -> None:
    staff = await checkout.staff()

    async def rows(**params) -> dict:
        response = await checkout.client.get(INVENTORY, headers=staff, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    low = await rows(low_stock="true")
    lily = await rows(q="lily")
    by_name_vi = await rows(q="lụa đỏ")
    bags = await rows(category="tui-xach")
    page2 = await rows(page=2, page_size=4)

    assert [r["sku"] for r in low["items"]] == ["lily-top-0", "mia-pants-0", "lily-top-2"]
    assert low["total"] == 3
    assert {str(DEN_S), str(PANTS)} <= {r["variant_id"] for r in low["items"]}
    assert {r["sku"] for r in lily["items"]} == {"lily-top-0", "lily-top-1", "lily-top-2"}
    assert {r["sku"] for r in by_name_vi["items"]} == {"lily-top-0", "lily-top-1", "lily-top-2"}
    assert ([r["sku"] for r in bags["items"]], bags["total"]) == (["nora-bag-0"], 1)
    assert ([r["sku"] for r in page2["items"]], page2["total"]) == (
        ["secret-top-0", "nora-bag-0"],
        6,
    )


async def test_stf07_a_receipt_and_an_adjustment_write_the_ledger(checkout: Checkout) -> None:
    staff = await checkout.staff()
    [(staff_id,)] = await checkout.shop.sql(
        "SELECT id FROM core.users WHERE email = 'staff@example.com'"
    )

    received = await adjust(
        checkout, staff, variant_id=str(KEM_M), delta=5, reason="RECEIVE", note="Nhập lô 12"
    )
    corrected = await adjust(
        checkout, staff, variant_id=str(KEM_M), delta=-2, reason="ADJUST", note="Hỏng 2 chiếc"
    )

    assert received.status_code == 201, received.text
    assert (received.json()["stock"], received.json()["low_stock"]) == (5, False)
    assert corrected.status_code == 201, corrected.text
    assert (corrected.json()["stock"], corrected.json()["low_stock"]) == (3, True)
    assert await checkout.stock(KEM_M) == 3
    assert await checkout.ledger(KEM_M) == [
        (-2, "ADJUST", None, staff_id),
        (5, "RECEIVE", None, staff_id),
    ]
    assert await checkout.events() == []  # the index carries no stock (B5 6-2)


@pytest.mark.parametrize(
    ("body", "expected", "field"),
    [
        ({"delta": -6, "reason": "ADJUST", "note": "x"}, (409, "INVALID_QUANTITY"), None),
        ({"delta": 0, "reason": "ADJUST", "note": "x"}, (422, "VALIDATION_ERROR"), ""),
        ({"delta": -1, "reason": "RECEIVE"}, (422, "VALIDATION_ERROR"), ""),  # a receipt adds
        ({"delta": -1, "reason": "ADJUST"}, (422, "VALIDATION_ERROR"), ""),  # says why
        ({"delta": 1, "reason": "ORDER_PLACED"}, (422, "VALIDATION_ERROR"), "reason"),
        ({"delta": 1}, (422, "VALIDATION_ERROR"), "reason"),
        ({"delta": "1", "reason": "RECEIVE"}, (422, "VALIDATION_ERROR"), "delta"),
        ({"delta": 1, "reason": "RECEIVE", "note": "x" * 256}, (422, "VALIDATION_ERROR"), "note"),
    ],
)
async def test_stf07_bad_adjustments_are_refused(checkout: Checkout, body, expected, field) -> None:
    staff = await checkout.staff()

    response = await adjust(checkout, staff, variant_id=str(KEM_S), **body)

    assert code(response) == expected, response.text
    if field is None:
        assert response.json()["stock"] == 5  # what is there (plan C7)
    else:
        assert any(field in e["field"] for e in response.json()["errors"])
    assert await checkout.stock(KEM_S) == 5 and await checkout.ledger(KEM_S) == []


async def test_stf07_an_unknown_variant(checkout: Checkout) -> None:
    staff = await checkout.staff()

    adjusted = await adjust(
        checkout, staff, variant_id=str(uuid.uuid4()), delta=1, reason="RECEIVE"
    )
    ledger = await ledger_of(checkout, staff, variant_id=str(uuid.uuid4()))

    assert code(adjusted) == (404, "NOT_FOUND") and code(ledger) == (404, "NOT_FOUND")


async def test_stf07_the_ledger_of_a_variant_newest_first_and_paged(checkout: Checkout) -> None:
    staff = await checkout.staff()
    placed = await checkout.placed([(KEM_S, 2)])
    received = await adjust(checkout, staff, variant_id=str(KEM_S), delta=4, reason="RECEIVE")
    assert received.status_code == 201, received.text

    response = await ledger_of(checkout, staff, variant_id=str(KEM_S))

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["page"], body["page_size"], body["total"]) == (1, 20, 2)
    assert [r["delta"] for r in body["items"]] == [4, -2]  # newest first
    receipt, sale = body["items"]
    assert receipt == {
        "id": receipt["id"],
        "created_at": receipt["created_at"],
        "variant_id": str(KEM_S),
        "sku": "lily-top-1",
        "delta": 4,
        "reason": "RECEIVE",
        "order_id": None,
        "order_code": None,
        "actor": {"id": receipt["actor"]["id"], "full_name": "Nguyễn Lan"},
        "note": None,
    }
    assert (sale["reason"], sale["order_id"], sale["order_code"], sale["actor"]) == (
        "ORDER_PLACED",
        placed["order"]["id"],
        placed["order"]["code"],
        None,
    )
    assert all(r["created_at"].endswith("Z") and uuid.UUID(r["id"]) for r in body["items"])

    second = (await ledger_of(checkout, staff, variant_id=str(KEM_S), page=2, page_size=1)).json()
    assert ([r["delta"] for r in second["items"]], second["total"], second["page"]) == ([-2], 2, 2)
    today = datetime.now(VIETNAM).date()
    tomorrow = (
        await ledger_of(
            checkout, staff, variant_id=str(KEM_S), **{"from": str(today + timedelta(days=1))}
        )
    ).json()
    yesterday_only = (
        await ledger_of(
            checkout, staff, variant_id=str(KEM_S), **{"to": str(today - timedelta(days=1))}
        )
    ).json()
    whole_day = (
        await ledger_of(
            checkout, staff, variant_id=str(KEM_S), **{"from": str(today), "to": str(today)}
        )
    ).json()
    assert (tomorrow["total"], yesterday_only["total"], whole_day["total"]) == (0, 0, 2)


async def test_stf07_the_ledger_of_every_variant(checkout: Checkout) -> None:
    """The "Sổ kho" entry of the admin menu names no variant."""
    staff = await checkout.staff()
    for variant_id, delta in ((KEM_S, 4), (BAG, 1)):
        received = await adjust(
            checkout, staff, variant_id=str(variant_id), delta=delta, reason="RECEIVE"
        )
        assert received.status_code == 201, received.text

    response = await ledger_of(checkout, staff)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert [(r["variant_id"], r["sku"], r["delta"]) for r in body["items"]] == [
        (str(BAG), "nora-bag-0", 1),  # newest first
        (str(KEM_S), "lily-top-1", 4),
    ]
    later = str(datetime.now(VIETNAM).date() + timedelta(days=1))
    assert (await ledger_of(checkout, staff, **{"from": later})).json()["total"] == 0


async def test_stf07_customers_and_guests_are_refused(checkout: Checkout) -> None:
    for headers, expected in (
        (checkout.headers, (403, "FORBIDDEN")),
        ({}, (401, "UNAUTHENTICATED")),
    ):
        assert code(await checkout.client.get(INVENTORY, headers=headers)) == expected
        refused = await adjust(checkout, headers, variant_id=str(BAG), delta=1, reason="RECEIVE")
        assert code(refused) == expected
        assert code(await ledger_of(checkout, headers, variant_id=str(SECRET))) == expected
    assert await checkout.stock(BAG) == 10


async def test_stf07_an_admin_may_adjust_too(checkout: Checkout) -> None:
    admin = await checkout.admin()

    response = await adjust(
        checkout, admin, variant_id=str(BAG), delta=-10, reason="ADJUST", note="Kiểm kê"
    )

    assert response.status_code == 201, response.text
    assert (response.json()["stock"], response.json()["low_stock"]) == (0, True)
