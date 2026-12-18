"""PRD-02 (SQL parity), PRD-07 and PRD-08: prices and promotions set by the Admin, and what
carts, quotes and orders charge afterwards (plan C8 sections 2 to 4, D15)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from tests.integration.orders import KEM_S
from tests.integration.products import LILY, MIA, NORA, SECRET, Studio, new_id, problem

from core_api.domain.pricing import PriceCalculator
from core_api.domain.seed import seed_id
from core_api.models.catalog import Product, Promotion
from core_api.repositories.catalog import _effective_price

pytestmark = pytest.mark.integration

SEEDED_SALE = seed_id("promotion", "lily-top")


def at(days: float, now: datetime | None = None) -> str:
    return ((now or datetime.now(UTC)) + timedelta(days=days)).isoformat()


def promotions_of(studio: Studio, id) -> str:
    return f"/admin/products/{id}/promotions"


async def promote(studio: Studio, id, sale: int, start: float, end: float, headers=None):
    now = datetime.now(UTC)  # one reading: two would differ by microseconds on Linux
    body = {"sale_price": sale, "starts_at": at(start, now), "ends_at": at(end, now)}
    return await studio.call(
        "POST", promotions_of(studio, id), headers=headers or studio.admin, json=body
    )


async def promoted(studio: Studio, id, sale: int, start: float, end: float) -> dict:
    response = await promote(studio, id, sale, start, end)
    assert response.status_code == 201, response.text
    return response.json()


async def unpriced(studio: Studio) -> str:
    created = await studio.create()
    await studio.variant(created["id"])
    await studio.uploaded(created["id"], color="Kem")
    return created["id"]


# --------------------------------------------------------------------------- prices


async def test_prd07_the_admin_prices_and_publishes(studio: Studio) -> None:
    id = await unpriced(studio)

    response = await studio.price(id, 250_000, publish=True)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["price"], body["status"], body["publish_missing"]) == (250_000, "PUBLISHED", [])
    shop = await studio.client.get(f"/api/v1/products/{body['slug']}")
    assert shop.json()["price"] == 250_000


async def test_prd07_a_price_alone_leaves_the_status(studio: Studio) -> None:
    id = await unpriced(studio)

    hidden = (await studio.price(id, 250_000)).json()
    shown = (await studio.price(LILY, 420_000)).json()

    assert (hidden["price"], hidden["status"]) == (250_000, "HIDDEN")
    assert (shown["price"], shown["status"], shown["sale_price"]) == (420_000, "PUBLISHED", 300_000)


async def test_prd07_publishing_needs_a_variant_and_a_photo(studio: Studio) -> None:
    created = await studio.create()

    response = await studio.price(created["id"], 250_000, publish=True)

    assert problem(response) == (409, "NOT_PUBLISHABLE")
    assert response.json()["missing"] == ["VARIANT", "IMAGE"]
    assert (await studio.product(created["id"]))["price"] is None  # rolled back


@pytest.mark.parametrize("price", [0, -1, 100_000_001, "250000", 1.5, None])
async def test_prd07_a_price_from_1_to_100_million(studio: Studio, price) -> None:
    response = await studio.call(
        "PUT", f"/admin/products/{LILY}/price", headers=studio.admin, json={"price": price}
    )

    assert problem(response) == (422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("PUT", f"/admin/products/{LILY}/price"),
        ("GET", f"/admin/products/{LILY}/promotions"),
        ("POST", f"/admin/products/{LILY}/promotions"),
        ("PATCH", f"/admin/promotions/{SEEDED_SALE}"),
        ("DELETE", f"/admin/promotions/{SEEDED_SALE}"),
    ],
)
async def test_prd07_prices_are_the_admins(studio: Studio, method, path) -> None:
    staff = await studio.call(method, path, json={"price": 1, "publish": False})
    customer = await studio.call(method, path, headers=studio.checkout.headers, json={})
    guest = await studio.call(method, path, headers={}, json={})

    assert problem(staff) == (403, "FORBIDDEN")
    assert problem(customer) == (403, "FORBIDDEN")
    assert problem(guest) == (401, "UNAUTHENTICATED")


# --------------------------------------------------------------------------- promotions


async def test_prd07_promotions_crud(studio: Studio) -> None:
    later = await promoted(studio, MIA, 300_000, 10, 20)
    now = await promoted(studio, MIA, 320_000, -1, 5)

    assert later | {"id": "", "starts_at": "", "ends_at": ""} == {
        "id": "",
        "product_id": str(MIA),
        "sale_price": 300_000,
        "starts_at": "",
        "ends_at": "",
        "state": "SCHEDULED",
    }
    assert later["starts_at"].endswith("Z") and now["state"] == "ACTIVE"
    listed = await studio.ok("GET", promotions_of(studio, MIA), headers=studio.admin)
    assert [p["id"] for p in listed["items"]] == [later["id"], now["id"]]  # newest first
    patched = await studio.ok(
        "PATCH",
        f"/admin/promotions/{later['id']}",
        headers=studio.admin,
        json={"sale_price": 280_000, "ends_at": at(30)},
    )
    assert (patched["sale_price"], patched["starts_at"]) == (280_000, later["starts_at"])
    await studio.ok("DELETE", f"/admin/promotions/{now['id']}", 204, headers=studio.admin)
    listed = await studio.ok("GET", promotions_of(studio, MIA), headers=studio.admin)
    assert [p["id"] for p in listed["items"]] == [later["id"]]


@pytest.mark.parametrize(
    ("product", "sale", "start", "end", "field"),
    [
        ("new", 100_000, 0, 1, "sale_price"),  # no price yet
        (MIA, 350_000, 0, 1, "sale_price"),  # not below the price
        (MIA, 400_000, 0, 1, "sale_price"),
        (MIA, 200_000, 1, 1, "ends_at"),
        (MIA, 200_000, 2, 1, "ends_at"),
    ],
)
async def test_prd07_promotion_rules(studio: Studio, product, sale, start, end, field) -> None:
    id = await unpriced(studio) if product == "new" else product

    response = await promote(studio, id, sale, start, end)

    assert problem(response) == (422, "VALIDATION_ERROR")
    assert response.json()["errors"][0]["field"] == field


async def test_prd07_times_carry_their_zone(studio: Studio) -> None:
    body = {"sale_price": 1000, "starts_at": "2027-01-01T00:00:00", "ends_at": at(9)}

    response = await studio.call(
        "POST", promotions_of(studio, MIA), headers=studio.admin, json=body
    )

    assert problem(response) == (422, "VALIDATION_ERROR")


async def test_prd07_overlaps_are_refused_adjacent_windows_allowed(studio: Studio) -> None:
    first = await promoted(studio, MIA, 300_000, 1, 3)
    start, end = first["starts_at"], first["ends_at"]

    clash = await promote(studio, MIA, 290_000, 2, 4)
    before = await studio.call(
        "POST",
        promotions_of(studio, MIA),
        headers=studio.admin,
        json={"sale_price": 310_000, "starts_at": at(-1), "ends_at": start},
    )
    after = await studio.call(
        "POST",
        promotions_of(studio, MIA),
        headers=studio.admin,
        json={"sale_price": 310_000, "starts_at": end, "ends_at": at(9)},
    )

    assert problem(clash) == (409, "PROMOTION_OVERLAP")
    assert clash.json()["promotion_id"] == first["id"]
    assert (before.status_code, after.status_code) == (201, 201)
    moved = await studio.call(
        "PATCH",
        f"/admin/promotions/{after.json()['id']}",
        headers=studio.admin,
        json={"starts_at": at(2)},
    )
    own = await studio.call(
        "PATCH", f"/admin/promotions/{first['id']}", headers=studio.admin, json={"ends_at": at(2.5)}
    )
    assert problem(moved) == (409, "PROMOTION_OVERLAP")
    assert moved.json()["promotion_id"] == first["id"]
    assert own.status_code == 200  # its own window is no clash


async def test_prd07_an_ended_promotion_is_read_only(studio: Studio) -> None:
    await studio.shop.sql(
        "UPDATE core.promotions SET starts_at = now() - interval '9 days', "
        "ends_at = now() - interval '1 day' WHERE id = :id",
        id=SEEDED_SALE,
    )

    listed = await studio.ok("GET", promotions_of(studio, LILY), headers=studio.admin)
    patched = await studio.call(
        "PATCH", f"/admin/promotions/{SEEDED_SALE}", headers=studio.admin, json={"sale_price": 1}
    )
    deleted = await studio.call("DELETE", f"/admin/promotions/{SEEDED_SALE}", headers=studio.admin)

    assert [p["state"] for p in listed["items"]] == ["ENDED"]
    assert problem(patched) == (422, "VALIDATION_ERROR")
    assert problem(deleted) == (422, "VALIDATION_ERROR")


async def test_prd07_unknown_promotions_and_products(studio: Studio) -> None:
    for method, path in [
        ("GET", promotions_of(studio, new_id())),
        ("POST", promotions_of(studio, new_id())),
        ("PATCH", f"/admin/promotions/{new_id()}"),
        ("DELETE", f"/admin/promotions/{new_id()}"),
        ("PUT", f"/admin/products/{new_id()}/price"),
    ]:
        body = {"price": 1} if method == "PUT" else {"sale_price": 1000}
        if method == "POST":
            body |= {"starts_at": at(0), "ends_at": at(1)}
        response = await studio.call(method, path, headers=studio.admin, json=body)
        assert problem(response) == (404, "NOT_FOUND"), (method, path)


async def test_prd07_concurrent_overlapping_promotions(studio: Studio) -> None:
    responses = await asyncio.gather(
        promote(studio, MIA, 300_000, 1, 5),
        promote(studio, MIA, 290_000, 2, 6),
        promote(studio, MIA, 280_000, 3, 7),
    )

    assert sorted(r.status_code for r in responses) == [201, 409, 409]
    listed = await studio.ok("GET", promotions_of(studio, MIA), headers=studio.admin)
    assert len(listed["items"]) == 1


async def test_prd07_a_lower_base_price_wins_over_a_sale(studio: Studio) -> None:
    product = (await studio.price(LILY, 250_000)).json()  # the sale is 300,000 (D15)

    assert (product["price"], product["sale_price"]) == (250_000, None)


# --------------------------------------------------------------------------- what buyers pay


async def test_prd07_cart_quote_and_order_use_the_new_price(studio: Studio) -> None:
    checkout, customer = studio.checkout, studio.checkout.headers
    await studio.ok("DELETE", f"/admin/promotions/{SEEDED_SALE}", 204, headers=studio.admin)
    await studio.price(LILY, 380_000)
    await studio.client.put(f"/api/v1/cart/items/{KEM_S}", headers=customer, json={"quantity": 1})

    async def prices() -> tuple[int, int]:
        cart = await studio.client.get("/api/v1/cart", headers=customer)
        quote = await checkout.quote([(KEM_S, 1)])
        return cart.json()["items"][0]["unit_price"], quote.json()["lines"][0]["unit_price"]

    assert await prices() == (380_000, 380_000)
    await promoted(studio, LILY, 333_000, -1, 3)
    assert await prices() == (333_000, 333_000)
    placed = await checkout.placed([(KEM_S, 1)])
    seen = await checkout.total([(KEM_S, 1)])
    await studio.price(LILY, 200_000)  # below the sale: 200,000 now
    stale = await checkout.place([(KEM_S, 1)], total=seen)

    assert problem(stale) == (409, "PRICE_CHANGED")
    order = await checkout.order(placed["order"]["code"], token=placed["order_token"])
    assert order.json()["items"][0]["unit_price"] == 333_000  # the snapshot stays (BR04)
    assert await prices() == (200_000, 200_000)


# --------------------------------------------------------------------------- PRD-02 SQL parity


async def test_prd02_the_sql_price_matches_the_calculator(studio: Studio) -> None:
    await promoted(studio, MIA, 200_000, -1, 1)
    await promoted(studio, MIA, 250_000, 1, 2)
    await promoted(studio, NORA, 499_999, -2, 0.0001)
    await studio.shop.sql(  # boundaries: one ending now-ish, one starting in a moment
        "INSERT INTO core.promotions (product_id, sale_price, starts_at, ends_at) VALUES "
        "(:secret, 90000, now() - interval '2 days', now() - interval '1 day'), "
        "(:secret, 80000, now() + interval '1 hour', now() + interval '2 hours')",
        secret=SECRET,
    )
    for moment in (
        datetime.now(UTC),
        datetime.now(UTC) + timedelta(days=1),  # MIA's first ends as the second starts
        datetime.now(UTC) + timedelta(days=1, microseconds=-1),
        datetime.now(UTC) + timedelta(hours=1, minutes=30),
        datetime.now(UTC) - timedelta(days=3),
    ):
        async with studio.shop.sessionmaker() as session:
            sql = dict((await session.execute(select(Product.id, _effective_price(moment)))).all())
            rows = list(await session.scalars(select(Promotion)))
            bases = dict((await session.execute(select(Product.id, Product.price))).all())
        for product, base in bases.items():
            mine = [p for p in rows if p.product_id == product]
            assert sql[product] == PriceCalculator().effective_price(base, mine, moment)


# --------------------------------------------------------------------------- PRD-08 events


async def test_prd08_prices_and_promotions_send_nothing_publishing_does(studio: Studio) -> None:
    id = await unpriced(studio)
    other = (await studio.create())["id"]
    studio.events.clear()
    await studio.price(id, 250_000)
    promotion = await promoted(studio, id, 200_000, 1, 2)
    path = f"/admin/promotions/{promotion['id']}"
    await studio.ok("PATCH", path, headers=studio.admin, json={"sale_price": 1})
    await studio.ok("DELETE", path, 204, headers=studio.admin)
    assert studio.events.sent == []

    await studio.price(id, 260_000, publish=True)
    await studio.price(id, 270_000, publish=True)  # already shown: nothing changes
    refused = await studio.price(other, 1, publish=True)

    assert problem(refused) == (409, "NOT_PUBLISHABLE")
    assert [(product, change, status) for *_, product, change, status in studio.events.sent] == [
        (id, "VISIBILITY", "PUBLISHED")
    ]
