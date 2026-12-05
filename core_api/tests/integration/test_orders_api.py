"""ORD-09: GET /orders, GET /orders/{code}, POST /orders/{code}/cancel and
POST /orders/{code}/tracking-link (UC09, UC10; plan C5 section 2, rules 6, 8; ADR 0025 D2, D7)."""

from __future__ import annotations

import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from tests.integration.accounts import code
from tests.integration.orders import (
    BAG,
    DEN_S,
    GUEST,
    KEM_S,
    NEAR,
    Checkout,
)
from tests.integration.test_catalog_api import MEDIA

pytestmark = pytest.mark.integration


def token_of(mail: dict) -> str:
    return parse_qs(urlsplit(mail["params"]["link"]).query)["token"][0]


async def age_history(checkout: Checkout, code_: str, days: int) -> None:
    """Moves the whole history of the order `days` further into the past (order kept)."""
    await checkout.shop.sql(
        "UPDATE core.order_status_history h "
        "SET created_at = h.created_at - make_interval(days => :days) "
        "FROM core.orders o WHERE o.id = h.order_id AND o.code = :code",
        days=days,
        code=code_,
    )


# --------------------------------------------------------------------------- list


async def test_ord09_my_orders_newest_first_with_filter_and_pages(checkout: Checkout) -> None:
    headers = checkout.headers
    codes = [
        (await checkout.placed([(KEM_S, 1)], email=None, headers=headers))["order"]["code"]
        for _ in range(3)
    ]
    cancelled = await checkout.cancel(codes[0], headers=headers)
    assert cancelled.status_code == 204, cancelled.text

    response = await checkout.client.get("/api/v1/orders", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["page"], body["page_size"], body["total"]) == (1, 20, 3)
    assert [o["code"] for o in body["items"]] == list(reversed(codes))
    newest = body["items"][0]
    assert newest == {
        "id": newest["id"],
        "code": codes[2],
        "status": "AWAITING_CONFIRMATION",
        "created_at": newest["created_at"],
        "subtotal": 300_000,
        "total": 318_000,
        "item_count": 1,
        "thumbnail_url": f"{MEDIA}/lily-top/1.webp",
        "payment": {"method": "COD", "status": "UNPAID"},
        "tracking_no": None,
    }
    assert body["items"][2]["status"] == "CANCELLED"

    filtered = (
        await checkout.client.get("/api/v1/orders", headers=headers, params={"status": "CANCELLED"})
    ).json()
    assert [o["code"] for o in filtered["items"]] == [codes[0]] and filtered["total"] == 1
    page2 = (
        await checkout.client.get(
            "/api/v1/orders", headers=headers, params={"page": 2, "page_size": 2}
        )
    ).json()
    assert ([o["code"] for o in page2["items"]], page2["total"], page2["page"]) == (
        [codes[0]],
        3,
        2,
    )
    bad = await checkout.client.get("/api/v1/orders", headers=headers, params={"status": "PAID"})
    assert code(bad) == (422, "VALIDATION_ERROR")


async def test_ord09_the_list_is_mine_alone(checkout: Checkout) -> None:
    await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)
    other = await checkout.other_customer()

    theirs = (await checkout.client.get("/api/v1/orders", headers=other)).json()
    anonymous = await checkout.client.get("/api/v1/orders")
    staff = await checkout.client.get("/api/v1/orders", headers=await checkout.staff())

    assert (theirs["items"], theirs["total"]) == ([], 0)
    assert code(anonymous) == (401, "UNAUTHENTICATED")
    assert code(staff) == (403, "FORBIDDEN")


# --------------------------------------------------------------------------- detail


async def test_ord09_the_detail_of_a_customer_order(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 2), (BAG, 1)], email=None, headers=checkout.headers)
    code_ = placed["order"]["code"]

    response = await checkout.order(code_, headers=checkout.headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == [
        {
            "variant_id": str(KEM_S),
            "product_slug": "lily-top",
            "product_name": "Lily Top",
            "color": "Kem",
            "size": "S",
            "unit_price": 300_000,
            "quantity": 2,
            "thumbnail_url": f"{MEDIA}/lily-top/1.webp",
            "review": None,  # not delivered, so not reviewed (plan C9)
        },
        {
            "variant_id": str(BAG),
            "product_slug": "nora-bag",
            "product_name": "Nora Bag",
            "color": "Nâu",
            "size": "Freesize",
            "unit_price": 500_000,
            "quantity": 1,
            "thumbnail_url": f"{MEDIA}/nora-bag/0.webp",
            "review": None,
        },
    ]
    assert (body["subtotal"], body["shipping_fee"], body["total"], body["item_count"]) == (
        1_100_000,
        0,
        1_100_000,
        3,
    )
    assert (body["receiver_name"], body["receiver_phone"], body["street"]) == (
        "Nguyễn An",
        "0912345678",
        "12 ngõ 5 Giải Phóng",
    )
    assert (body["ward_code"], body["ward_name"], body["province_name"]) == (
        NEAR,
        "Phường Gần",
        "Thành phố Thử",
    )
    assert body["payment"] == {
        "method": "COD",
        "status": "UNPAID",
        "amount": 1_100_000,
        "paid_at": None,
    }
    [first] = body["history"]
    assert (first["status"], first["note"]) == ("AWAITING_CONFIRMATION", None)
    assert first["created_at"].endswith("Z")
    assert (body["can_cancel"], body["tracking_no"], body["thumbnail_url"]) == (
        True,
        None,
        f"{MEDIA}/lily-top/1.webp",
    )
    assert body["id"] == placed["order"]["id"] and body["code"] == code_


async def test_ord09_only_the_owner_sees_a_customer_order(checkout: Checkout) -> None:
    code_ = (await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers))["order"][
        "code"
    ]

    other = await checkout.order(code_, headers=await checkout.other_customer())
    anonymous = await checkout.order(code_)
    with_token = await checkout.order(code_, token="whatever")
    staff = await checkout.order(code_, headers=await checkout.staff())
    missing = await checkout.order("0000000000", headers=checkout.headers)

    assert code(other) == (404, "NOT_FOUND")
    assert code(anonymous) == (401, "UNAUTHENTICATED")
    assert code(with_token) == (404, "NOT_FOUND")
    assert code(staff) == (403, "FORBIDDEN")
    assert code(missing) == (404, "NOT_FOUND")


async def test_ord09_a_guest_opens_the_order_with_the_token(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_, token = placed["order"]["code"], placed["order_token"]

    mine = await checkout.order(code_, token=token)
    wrong = await checkout.order(code_, token=token[:-1] + ("a" if token[-1] != "a" else "b"))
    none = await checkout.order(code_)
    signed_in = await checkout.order(code_, headers=checkout.headers, token=token)

    assert mine.status_code == 200 and mine.json()["code"] == code_
    assert code(wrong) == (404, "NOT_FOUND")
    assert code(none) == (401, "UNAUTHENTICATED")
    assert code(signed_in) == (404, "NOT_FOUND")  # a Customer is judged by ownership (B6 3-3)


async def test_ord09_the_guest_link_expires_after_guest_link_days(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_, token = placed["order"]["code"], placed["order_token"]
    assert (await checkout.cancel(code_, token=token)).status_code == 204

    # A day of margin on each side: the database clock is not the service's (accounts.lasts).
    await age_history(checkout, code_, 6)
    still = await checkout.order(code_, token=token)
    await age_history(checkout, code_, 2)  # eight days: the link is gone
    expired = await checkout.order(code_, token=token)
    wrong = await checkout.order(code_, token="other")

    assert still.status_code == 200 and still.json()["status"] == "CANCELLED"
    assert code(expired) == (410, "ORDER_TOKEN_EXPIRED")
    assert code(wrong) == (404, "NOT_FOUND")  # a wrong token learns nothing


async def test_ord09_an_open_order_never_expires(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    await age_history(checkout, placed["order"]["code"], 400)

    response = await checkout.order(placed["order"]["code"], token=placed["order_token"])

    assert response.status_code == 200


# --------------------------------------------------------------------------- cancel


async def test_ord09_a_guest_cancels_stock_comes_back_with_ledger_history_and_mail(
    checkout: Checkout,
) -> None:
    placed = await checkout.placed([(KEM_S, 2), (DEN_S, 1)])
    code_, token = placed["order"]["code"], placed["order_token"]
    assert (await checkout.stock(KEM_S), await checkout.stock(DEN_S)) == (3, 1)

    response = await checkout.cancel(code_, reason="Đặt nhầm size", token=token)

    assert response.status_code == 204, response.text
    assert response.content == b""
    assert (await checkout.stock(KEM_S), await checkout.stock(DEN_S)) == (5, 2)
    order_id = uuid.UUID(placed["order"]["id"])
    assert await checkout.ledger(KEM_S) == [
        (2, "ORDER_CANCELLED", order_id, None),
        (-2, "ORDER_PLACED", order_id, None),
    ]
    detail = (await checkout.order(code_, token=token)).json()
    assert (detail["status"], detail["can_cancel"]) == ("CANCELLED", False)
    assert [(h["status"], h["note"]) for h in detail["history"]] == [
        ("AWAITING_CONFIRMATION", None),
        ("CANCELLED", "Đặt nhầm size"),
    ]
    assert detail["payment"]["status"] == "UNPAID"  # COD: nothing to refund
    [mail] = await checkout.mails("ORDER_CANCELLED")
    assert mail["to"] == GUEST
    assert mail["params"] == {
        "name": "Nguyễn An",
        "code": code_,
        "link": f"http://localhost:3000/orders/{code_}?token={token}",
        "reason": "Đặt nhầm size",
    }


async def test_ord09_a_customer_cancels_with_the_actor_recorded(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)
    code_ = placed["order"]["code"]
    [(user_id,)] = await checkout.shop.sql(
        "SELECT id FROM core.users WHERE email = 'lan@example.com'"
    )

    response = await checkout.cancel(code_, headers=checkout.headers)

    assert response.status_code == 204, response.text
    rows = await checkout.shop.sql(
        "SELECT h.status, h.actor_id, h.note FROM core.order_status_history h JOIN core.orders o "
        "ON o.id = h.order_id WHERE o.code = :code ORDER BY h.created_at",
        code=code_,
    )
    assert rows == [("AWAITING_CONFIRMATION", user_id, None), ("CANCELLED", user_id, "Đổi ý")]
    assert await checkout.ledger(KEM_S) == [
        (1, "ORDER_CANCELLED", uuid.UUID(placed["order"]["id"]), user_id),
        (-1, "ORDER_PLACED", uuid.UUID(placed["order"]["id"]), user_id),
    ]
    [mail] = await checkout.mails("ORDER_CANCELLED")
    assert mail["to"] == "lan@example.com"
    assert mail["params"]["link"] == f"http://localhost:3000/account/orders/{code_}"


async def test_ord09_a_second_cancel_cannot_cancel(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_, token = placed["order"]["code"], placed["order_token"]
    assert (await checkout.cancel(code_, token=token)).status_code == 204

    again = await checkout.cancel(code_, token=token)

    assert code(again) == (409, "CANNOT_CANCEL")
    assert await checkout.stock(KEM_S) == 5  # given back once
    assert len(await checkout.mails("ORDER_CANCELLED")) == 1


async def test_ord09_a_confirmed_order_cannot_be_cancelled_by_its_buyer(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_, token = placed["order"]["code"], placed["order_token"]
    await checkout.shop.sql(
        "UPDATE core.orders SET status = 'CONFIRMED' WHERE code = :code", code=code_
    )

    detail = (await checkout.order(code_, token=token)).json()
    refused = await checkout.cancel(code_, token=token)

    assert detail["can_cancel"] is False
    assert code(refused) == (409, "CANNOT_CANCEL")  # UC10 1a
    assert await checkout.stock(KEM_S) == 4


async def test_ord09_cancel_needs_the_owner_and_a_reason(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)
    code_ = placed["order"]["code"]

    other = await checkout.cancel(code_, headers=await checkout.other_customer())
    anonymous = await checkout.cancel(code_)
    staff = await checkout.cancel(code_, headers=await checkout.staff())
    blank = await checkout.cancel(code_, reason="  ", headers=checkout.headers)
    long = await checkout.cancel(code_, reason="x" * 256, headers=checkout.headers)

    assert code(other) == (404, "NOT_FOUND")
    assert code(anonymous) == (401, "UNAUTHENTICATED")
    assert code(staff) == (403, "FORBIDDEN")
    assert code(blank) == (422, "VALIDATION_ERROR")
    assert code(long) == (422, "VALIDATION_ERROR")
    assert (await checkout.order(code_, headers=checkout.headers)).json()["status"] == (
        "AWAITING_CONFIRMATION"
    )


# --------------------------------------------------------------------------- tracking link (D2)


async def test_ord09_the_tracking_link_is_rotated_for_the_right_email(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_, old = placed["order"]["code"], placed["order_token"]

    response = await checkout.tracking_link(code_, GUEST.upper())

    assert response.status_code == 202 and response.content == b""
    [mail] = await checkout.mails("ORDER_TRACKING_LINK")
    new = token_of(mail)
    assert mail["to"] == GUEST and new != old
    assert mail["params"]["link"] == f"http://localhost:3000/orders/{code_}?token={new}"
    assert mail["params"] | {"link": ""} == {"name": "Nguyễn An", "code": code_, "link": ""}
    assert code(await checkout.order(code_, token=old)) == (404, "NOT_FOUND")
    assert (await checkout.order(code_, token=new)).status_code == 200


async def test_ord09_the_tracking_link_tells_nothing_otherwise(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    customer = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)
    expired = await checkout.placed([(KEM_S, 1)])
    assert (
        await checkout.cancel(expired["order"]["code"], token=expired["order_token"])
    ).status_code == 204
    await age_history(checkout, expired["order"]["code"], 8)

    responses = [
        await checkout.tracking_link(placed["order"]["code"], "someone@example.com"),
        await checkout.tracking_link(customer["order"]["code"], "lan@example.com"),
        await checkout.tracking_link(expired["order"]["code"], GUEST),
        await checkout.tracking_link("0000000000", GUEST),
    ]

    assert [r.status_code for r in responses] == [202] * 4
    assert await checkout.mails("ORDER_TRACKING_LINK") == []
    assert (
        await checkout.order(placed["order"]["code"], token=placed["order_token"])
    ).status_code == 200
    bad = await checkout.client.post(
        f"/api/v1/orders/{placed['order']['code']}/tracking-link", json={"email": "nope"}
    )
    assert code(bad) == (422, "VALIDATION_ERROR")
