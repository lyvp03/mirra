"""ORD-05: POST /checkout/quote (UC07.1, UC07.2; plan C5 section 2, rules 1, 2)."""

from __future__ import annotations

import pytest
from tests.integration.accounts import code
from tests.integration.orders import (
    BAG,
    FAR,
    KEM_M,
    KEM_S,
    NEAR,
    SECRET,
    UNKNOWN,
    Checkout,
)
from tests.integration.test_catalog_api import MEDIA

pytestmark = pytest.mark.integration


async def test_ord05_a_quote_prices_weighs_and_ships_the_lines(checkout: Checkout) -> None:
    response = await checkout.quote([(KEM_S, 1)], NEAR)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lines"] == [
        {
            "variant_id": str(KEM_S),
            "product_id": str(checkout_product := body["lines"][0]["product_id"]),
            "product_slug": "lily-top",
            "product_name": "Lily Top",
            "color": "Kem",
            "size": "S",
            "quantity": 1,
            "unit_price": 300_000,
            "original_price": 400_000,
            "in_stock": True,
            "available": None,
            "purchasable": True,
            "thumbnail_url": f"{MEDIA}/lily-top/1.webp",
        }
    ]
    assert checkout_product
    assert (body["subtotal"], body["weight_g"]) == (300_000, 180)
    assert body["shipping"] == {"fee": 18_000, "distance_km": 0.0, "free": False}
    assert (body["total"], body["problems"]) == (318_000, [])


async def test_ord05_without_a_ward_the_fee_and_total_are_unknown(checkout: Checkout) -> None:
    body = (await checkout.quote([(KEM_S, 1)], ward=None)).json()

    assert (body["shipping"], body["total"], body["subtotal"]) == (None, None, 300_000)


async def test_ord05_an_unknown_ward_is_refused(checkout: Checkout) -> None:
    response = await checkout.quote([(KEM_S, 1)], ward="00000")

    assert code(response) == (422, "INVALID_WARD")
    assert response.json()["errors"][0]["field"] == "ward_code"


@pytest.mark.parametrize(
    ("lines", "ward", "fee", "free"),
    [
        ([(KEM_S, 2)], NEAR, 0, True),  # 600,000 >= 499,000 within 30 km
        ([(KEM_S, 2)], FAR, 30_000, False),  # about 144.6 km: third tier, no free rule
        ([(BAG, 1)], NEAR, 0, True),  # 500,000
        ([(KEM_S, 1)], FAR, 30_000, False),
        ([(KEM_S, 1), (BAG, 1)], FAR, 0, True),  # 800,000 >= 799,000 anywhere
    ],
)
async def test_ord05_free_shipping_rules_of_b1(checkout: Checkout, lines, ward, fee, free) -> None:
    body = (await checkout.quote(lines, ward)).json()

    assert (body["shipping"]["fee"], body["shipping"]["free"]) == (fee, free)
    assert body["total"] == body["subtotal"] + fee


async def test_ord05_the_far_ward_is_about_145_km_by_road(checkout: Checkout) -> None:
    body = (await checkout.quote([(KEM_S, 1)], FAR)).json()

    assert body["shipping"]["distance_km"] == pytest.approx(144.6, abs=0.1)


async def test_ord05_problems_are_listed_per_line_never_a_409(checkout: Checkout) -> None:
    response = await checkout.quote([(UNKNOWN, 1), (SECRET, 1), (KEM_M, 1), (KEM_S, 6)], NEAR)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["problems"] == [
        {"variant_id": str(UNKNOWN), "code": "NOT_FOUND", "available": None},
        {"variant_id": str(SECRET), "code": "PRODUCT_UNAVAILABLE", "available": None},
        {"variant_id": str(KEM_M), "code": "OUT_OF_STOCK", "available": 0},
        {"variant_id": str(KEM_S), "code": "OUT_OF_STOCK", "available": 5},
    ]
    # The unknown variant has no line; the hidden one is shown but not priced (ADR 0021).
    assert [line["variant_id"] for line in body["lines"]] == [str(SECRET), str(KEM_M), str(KEM_S)]
    hidden = body["lines"][0]
    assert (hidden["purchasable"], hidden["unit_price"], hidden["original_price"]) == (
        False,
        None,
        100_000,
    )
    short = body["lines"][2]
    assert (short["in_stock"], short["available"], short["quantity"]) == (False, 5, 6)
    # Purchasable lines count (rule 1): the hidden one does not; the sold-out ones still do,
    # as in the cart (the order itself is refused by POST /orders).
    assert (body["subtotal"], body["weight_g"]) == (7 * 300_000, 7 * 180)


async def test_ord05_a_signed_in_customer_may_ask_but_staff_may_not(checkout: Checkout) -> None:
    mine = await checkout.quote([(KEM_S, 1)], NEAR, headers=checkout.headers)
    theirs = await checkout.quote([(KEM_S, 1)], NEAR, headers=await checkout.staff())

    assert mine.status_code == 200
    assert code(theirs) == (403, "FORBIDDEN")


@pytest.mark.parametrize(
    "body",
    [
        {"lines": []},
        {"lines": [{"variant_id": str(KEM_S), "quantity": 1}] * 2},  # one line per variant
        {"lines": [{"variant_id": str(KEM_S), "quantity": 0}]},
        {"lines": [{"variant_id": str(KEM_S), "quantity": 11}]},
        {
            "lines": [{"variant_id": str(KEM_S), "quantity": 1}]
            + [{"variant_id": str(BAG), "quantity": 1}] * 50
        },
        {"lines": [{"variant_id": "x", "quantity": 1}]},
    ],
)
async def test_ord05_bad_bodies_are_validation_errors(checkout: Checkout, body: dict) -> None:
    response = await checkout.client.post("/api/v1/checkout/quote", json=body)

    assert code(response) == (422, "VALIDATION_ERROR")
