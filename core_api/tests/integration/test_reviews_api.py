"""ADM-06: reviews (B5 3-2, 3-3; UC11; plan C9 rule 5, D11-D15): who may review which line, one
review per line also when two arrive at once, the public and moderation lists, hiding, and the
ratings on every product shape and on the buyer's order."""

from __future__ import annotations

import asyncio
import logging
import uuid

import pytest
from tests.integration.accounts import code
from tests.integration.orders import API, BAG, DEN_S, KEM_S, Checkout

from core_api.domain.seed import seed_id

pytestmark = pytest.mark.integration

LILY = seed_id("product", "lily-top")
NORA = seed_id("product", "nora-bag")


async def delivered(checkout: Checkout, lines, headers=None) -> dict:
    placed = await checkout.placed(lines, email=None, headers=headers or checkout.headers)
    await checkout.set_status(placed["order"]["code"], "DELIVERED")
    return placed["order"]


async def review(checkout: Checkout, order_code: str, variant, headers=None, **body):
    body = {"variant_id": str(variant), "rating": 5} | body
    sent = checkout.headers if headers is None else headers
    return await checkout.client.post(f"{API}/orders/{order_code}/reviews", json=body, headers=sent)


async def ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json()


async def test_adm06_the_owner_reviews_a_delivered_line(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])

    body = await ok(
        await review(checkout, order["code"], KEM_S, rating=4, content="  Vải mát, đẹp  "), 201
    )

    assert body == {
        "rating": 4,
        "content": "Vải mát, đẹp",
        "created_at": body["created_at"],
        "author": "Lan N.",  # "Nguyễn Lan" (D13)
        "color": "Kem",
        "size": "S",
    }
    assert body["created_at"].endswith("Z")


async def test_adm06_who_may_review_which_line(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])
    open_order = (await checkout.placed([(DEN_S, 1)], email=None, headers=checkout.headers))[
        "order"
    ]
    returned = await delivered(checkout, [(BAG, 1)])
    await checkout.set_status(returned["code"], "RETURNED")
    guest_order = (await checkout.placed([(BAG, 1)]))["order"]
    await checkout.set_status(guest_order["code"], "DELIVERED")
    other = await checkout.other_customer()
    staff = await checkout.staff()

    assert code(await review(checkout, order["code"], KEM_S, headers={})) == (
        401,
        "UNAUTHENTICATED",
    )  # guests cannot review (D11)
    assert code(await review(checkout, order["code"], KEM_S, headers=staff)) == (403, "FORBIDDEN")
    assert code(await review(checkout, order["code"], KEM_S, headers=other)) == (404, "NOT_FOUND")
    assert code(await review(checkout, guest_order["code"], BAG)) == (404, "NOT_FOUND")  # D12
    assert code(await review(checkout, "0000000000", KEM_S)) == (404, "NOT_FOUND")
    assert code(await review(checkout, open_order["code"], DEN_S)) == (409, "REVIEW_NOT_ALLOWED")
    assert code(await review(checkout, returned["code"], BAG)) == (409, "REVIEW_NOT_ALLOWED")
    assert code(await review(checkout, order["code"], BAG)) == (409, "REVIEW_NOT_ALLOWED")
    assert code(await review(checkout, order["code"], uuid.uuid4())) == (409, "REVIEW_NOT_ALLOWED")
    await ok(await review(checkout, order["code"], KEM_S), 201)
    assert code(await review(checkout, order["code"], KEM_S)) == (409, "ALREADY_REVIEWED")


@pytest.mark.parametrize(
    "body",
    [
        {"rating": 0},
        {"rating": 6},
        {"rating": "5"},
        {"rating": 4.5},
        {"content": "x" * 2001},
        {"content": "a\x00b"},
        {"rating": 5, "photo": "a.png"},  # unknown members are refused
    ],
)
async def test_adm06_bad_reviews_are_validation_errors(checkout: Checkout, body: dict) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])

    assert code(await review(checkout, order["code"], KEM_S, **body)) == (422, "VALIDATION_ERROR")


async def test_adm06_text_is_optional_and_2000_characters_fit(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1), (BAG, 1)])

    plain = await ok(await review(checkout, order["code"], KEM_S, content="   "), 201)
    long = await ok(await review(checkout, order["code"], BAG, content="x" * 2000), 201)

    assert plain["content"] is None
    assert len(long["content"]) == 2000


async def test_adm06_two_reviews_of_one_line_at_once_keep_one(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])

    first, second = await asyncio.gather(
        review(checkout, order["code"], KEM_S, rating=5),
        review(checkout, order["code"], KEM_S, rating=1),
    )

    assert sorted([first.status_code, second.status_code]) == [201, 409]
    refused = first if first.status_code == 409 else second
    assert refused.json()["code"] == "ALREADY_REVIEWED"
    rows = await checkout.shop.sql("SELECT rating FROM core.reviews")
    assert len(rows) == 1


async def test_adm06_ratings_on_every_product_shape_and_the_order(checkout: Checkout) -> None:
    first = await delivered(checkout, [(KEM_S, 1), (BAG, 1)])
    second = await delivered(checkout, [(DEN_S, 1)])
    await ok(await review(checkout, first["code"], KEM_S, rating=5, content="Đẹp"), 201)
    await ok(await review(checkout, first["code"], BAG, rating=2), 201)
    await ok(await review(checkout, second["code"], DEN_S, rating=4), 201)

    cards = await ok(await checkout.client.get(f"{API}/products"))
    by_slug = {c["slug"]: (c["rating_avg"], c["rating_count"]) for c in cards["items"]}
    detail = await ok(await checkout.client.get(f"{API}/products/lily-top"))
    mine = await ok(await checkout.order(first["code"], headers=checkout.headers))

    assert by_slug["lily-top"] == (4.5, 2)
    assert by_slug["nora-bag"] == (2.0, 1)
    assert by_slug["mia-pants"] == (None, 0)  # no reviews
    assert (detail["rating_avg"], detail["rating_count"]) == (4.5, 2)
    reviews = {i["variant_id"]: i["review"] for i in mine["items"]}
    assert reviews[str(KEM_S)] == {
        "rating": 5,
        "content": "Đẹp",
        "hidden": False,
        "created_at": reviews[str(KEM_S)]["created_at"],
    }
    assert reviews[str(BAG)]["rating"] == 2


async def test_adm06_an_unreviewed_line_has_no_review(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])
    admin = await checkout.admin()

    mine = await ok(await checkout.order(order["code"], headers=checkout.headers))
    staff_view = await ok(await checkout.admin_order(order["id"], admin))

    assert [i["review"] for i in mine["items"]] == [None]
    assert [i["review"] for i in staff_view["items"]] == [None]


async def test_adm06_the_public_list_shows_visible_reviews_newest_first(
    checkout: Checkout,
) -> None:
    first = await delivered(checkout, [(KEM_S, 1)])
    second = await delivered(checkout, [(DEN_S, 1)])
    await ok(await review(checkout, first["code"], KEM_S, rating=3), 201)
    await ok(await review(checkout, second["code"], DEN_S, rating=5), 201)
    await checkout.shop.sql(  # a clear order, whatever the database clock does
        "UPDATE core.reviews SET created_at = created_at - interval '1 day' WHERE variant_id = :v",
        v=KEM_S,
    )

    page = await ok(await checkout.client.get(f"{API}/products/lily-top/reviews"))
    paged = await ok(
        await checkout.client.get(
            f"{API}/products/lily-top/reviews", params={"page": 2, "page_size": 1}
        )
    )

    assert [(r["rating"], r["color"]) for r in page["items"]] == [(5, "Đen"), (3, "Kem")]
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 2)
    assert [r["rating"] for r in paged["items"]] == [3]
    for slug in ("secret-top", "nope"):  # hidden or unknown products
        response = await checkout.client.get(f"{API}/products/{slug}/reviews")
        assert code(response) == (404, "NOT_FOUND")


async def test_adm06_staff_hide_and_show_a_review(checkout: Checkout, caplog) -> None:
    caplog.set_level(logging.INFO, logger="core_api.services.catalog_admin")
    first = await delivered(checkout, [(KEM_S, 1)])
    second = await delivered(checkout, [(DEN_S, 1)])
    await ok(await review(checkout, first["code"], KEM_S, rating=5), 201)
    await ok(await review(checkout, second["code"], DEN_S, rating=2), 201)
    staff = await checkout.staff()
    path = f"{API}/admin/reviews/{second['id']}/{DEN_S}"

    hidden = await ok(await checkout.client.patch(path, json={"hidden": True}, headers=staff))
    public = await ok(await checkout.client.get(f"{API}/products/lily-top/reviews"))
    card = await ok(await checkout.client.get(f"{API}/products/lily-top"))
    mine = await ok(await checkout.order(second["code"], headers=checkout.headers))

    assert hidden == {
        "order_id": second["id"],
        "order_code": second["code"],
        "variant_id": str(DEN_S),
        "product_id": str(LILY),
        "product_name": "Lily Top",
        "color": "Đen",
        "size": "S",
        "rating": 2,
        "content": None,
        "hidden": True,
        "created_at": hidden["created_at"],
        "author": {
            "id": hidden["author"]["id"],
            "full_name": "Nguyễn Lan",
            "email": "lan@example.com",
        },
    }
    assert [r["rating"] for r in public["items"]] == [5]
    assert (card["rating_avg"], card["rating_count"]) == (5.0, 1)  # out of the average too
    assert mine["items"][0]["review"]["hidden"] is True  # the author still sees it
    assert '"action": "review.hide"' in caplog.text

    shown = await ok(await checkout.client.patch(path, json={"hidden": False}, headers=staff))
    card = await ok(await checkout.client.get(f"{API}/products/lily-top"))
    assert shown["hidden"] is False
    assert (card["rating_avg"], card["rating_count"]) == (3.5, 2)


async def test_adm06_the_moderation_list_and_its_filters(checkout: Checkout) -> None:
    first = await delivered(checkout, [(KEM_S, 1), (BAG, 1)])
    await ok(await review(checkout, first["code"], KEM_S, rating=5), 201)
    await ok(await review(checkout, first["code"], BAG, rating=1), 201)
    admin = await checkout.admin()
    await checkout.client.patch(
        f"{API}/admin/reviews/{first['id']}/{BAG}", json={"hidden": True}, headers=admin
    )

    async def listed(**params) -> list[tuple[str, int]]:
        page = await ok(
            await checkout.client.get(f"{API}/admin/reviews", headers=admin, params=params)
        )
        return sorted((r["product_name"], r["rating"]) for r in page["items"])

    assert await listed() == [("Lily Top", 5), ("Nora Bag", 1)]  # hidden ones too
    assert await listed(hidden="true") == [("Nora Bag", 1)]
    assert await listed(hidden="false") == [("Lily Top", 5)]
    assert await listed(rating=5) == [("Lily Top", 5)]
    assert await listed(product_id=str(NORA)) == [("Nora Bag", 1)]
    bad = await checkout.client.get(f"{API}/admin/reviews", headers=admin, params={"rating": 6})
    assert code(bad) == (422, "VALIDATION_ERROR")


async def test_adm06_moderation_needs_staff(checkout: Checkout) -> None:
    order = await delivered(checkout, [(KEM_S, 1)])
    await ok(await review(checkout, order["code"], KEM_S), 201)
    path = f"{API}/admin/reviews/{order['id']}/{KEM_S}"
    staff = await checkout.staff()

    assert code(await checkout.client.get(f"{API}/admin/reviews", headers=checkout.headers)) == (
        403,
        "FORBIDDEN",
    )
    assert code(await checkout.client.patch(path, json={"hidden": True})) == (
        401,
        "UNAUTHENTICATED",
    )
    unknown = await checkout.client.patch(
        f"{API}/admin/reviews/{order['id']}/{BAG}", json={"hidden": True}, headers=staff
    )
    assert code(unknown) == (404, "NOT_FOUND")
