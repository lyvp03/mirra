"""PAC-07, PAC-08: the server cart and the merge of a browser cart (UC06; plan C4 section 2,
rules 4, 5; ADR 0021)."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from tests.integration.accounts import Shop, code
from tests.integration.test_catalog_api import MEDIA, shop_catalog
from tests.integration.test_seed import TABLES, Announcements, MemoryStorage

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.seed import seed_id
from core_api.services.seed import SeedService

pytestmark = pytest.mark.integration

CART = "/api/v1/cart"
MERGE = f"{CART}/merge"

KEM_M = seed_id("variant", "lily-top-0")  # stock 0
KEM_S = seed_id("variant", "lily-top-1")  # stock 5, on sale 300,000 instead of 400,000
DEN_S = seed_id("variant", "lily-top-2")  # stock 2
PANTS = seed_id("variant", "mia-pants-0")  # stock 0
BAG = seed_id("variant", "nora-bag-0")  # stock 10, 500,000
SECRET = seed_id("variant", "secret-top-0")  # hidden product
UNKNOWN = uuid.UUID(int=7)


class Cart:
    """One signed-in customer, on a small seeded catalog."""

    def __init__(self, shop: Shop, headers: dict[str, str]) -> None:
        self.shop, self.client, self.headers = shop, shop.client, headers

    async def get(self, headers: dict[str, str] | None = None):
        return await self.client.get(CART, headers=headers or self.headers)

    async def put(self, variant: uuid.UUID, quantity, headers: dict[str, str] | None = None):
        return await self.client.put(
            f"{CART}/items/{variant}", headers=headers or self.headers, json={"quantity": quantity}
        )

    async def delete(self, variant: uuid.UUID):
        return await self.client.delete(f"{CART}/items/{variant}", headers=self.headers)

    async def merge(self, lines, key: str | None = None, headers: dict[str, str] | None = None):
        sent = dict(headers or self.headers)
        if key is not None:
            sent["Idempotency-Key"] = key
        body = {"lines": [{"variant_id": str(v), "quantity": q} for v, q in lines]}
        return await self.client.post(MERGE, headers=sent, json=body)

    async def quantities(self, headers: dict[str, str] | None = None) -> dict[str, int]:
        response = await self.get(headers)
        assert response.status_code == 200, response.text
        return {line["variant_id"]: line["quantity"] for line in response.json()["items"]}

    async def other_customer(self) -> dict[str, str]:
        await self.shop.register(email="mai@example.com")
        headers, _ = await self.shop.session("mai@example.com")
        return headers


async def empty_catalog(sessionmaker) -> None:
    async with sessionmaker() as session:
        await session.execute(text(f"TRUNCATE {', '.join(f'core.{t}' for t in TABLES)} CASCADE"))
        await session.commit()


@pytest.fixture
async def cart(shop: Shop) -> AsyncIterator[Cart]:
    await empty_catalog(shop.sessionmaker)
    seeder = SeedService(
        lambda: SqlAlchemyUnitOfWork(shop.sessionmaker), MemoryStorage(), Announcements()
    )
    await seeder.seed(shop_catalog())
    await shop.sql("UPDATE core.products SET status = 'HIDDEN' WHERE slug = 'secret-top'")
    await shop.sql("UPDATE core.promotions SET starts_at = now() - interval '1 day'")
    async for key in shop.redis.scan_iter("core:idem:*"):
        await shop.redis.delete(key)
    await shop.register()
    headers, _ = await shop.session()
    yield Cart(shop, headers)
    await empty_catalog(shop.sessionmaker)


# --------------------------------------------------------------------------- PAC-07 GET, PUT


async def test_pac07_a_new_customer_has_an_empty_cart(cart: Cart) -> None:
    response = await cart.get()

    assert (response.status_code, response.json()) == (200, {"items": [], "subtotal": 0})


async def test_pac07_a_line_carries_price_stock_and_photo(cart: Cart) -> None:
    response = await cart.put(KEM_S, 2)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "items": [
            {
                "variant_id": str(KEM_S),
                "product_id": str(seed_id("product", "lily-top")),
                "product_slug": "lily-top",
                "product_name": "Lily Top",
                "color": "Kem",
                "size": "S",
                "quantity": 2,
                "unit_price": 300_000,  # the promotion
                "original_price": 400_000,
                "in_stock": True,
                "available": None,
                "purchasable": True,
                "thumbnail_url": f"{MEDIA}/lily-top/1.webp",  # first photo of the colour
            }
        ],
        "subtotal": 600_000,
    }
    assert (await cart.get()).json() == response.json()


async def test_pac07_put_sets_and_never_adds(cart: Cart) -> None:
    await cart.put(KEM_S, 1)
    response = await cart.put(KEM_S, 3)

    assert [line["quantity"] for line in response.json()["items"]] == [3]


async def test_pac07_a_product_without_photos_has_no_thumbnail(cart: Cart) -> None:
    await cart.shop.sql("DELETE FROM core.product_images WHERE object_key LIKE 'lily-top/%'")

    [line] = (await cart.put(KEM_S, 1)).json()["items"]

    assert line["thumbnail_url"] is None


async def test_pac07_the_fallback_photo_is_the_products_first(cart: Cart) -> None:
    # Kem comes first by SKU, so the product's first photo is Kem's; Đen has one photo.
    await cart.shop.sql("DELETE FROM core.product_images WHERE object_key = 'lily-top/0.webp'")
    await cart.put(DEN_S, 1)

    [den] = (await cart.get()).json()["items"]

    assert den["thumbnail_url"] == f"{MEDIA}/lily-top/1.webp"


async def test_pac07_lines_by_product_then_colour_and_size(cart: Cart) -> None:
    await cart.put(BAG, 1)
    await cart.put(KEM_S, 1)
    await cart.put(DEN_S, 1)

    items = (await cart.get()).json()["items"]

    assert [(i["product_slug"], i["color"]) for i in items] == [
        ("lily-top", "Kem"),
        ("lily-top", "Đen"),
        ("nora-bag", "Nâu"),
    ]
    assert (await cart.get()).json()["subtotal"] == 300_000 * 2 + 500_000


@pytest.mark.parametrize("quantity", [0, 11, -1, "3", 2.5, None, True])
async def test_pac07_a_quantity_from_one_to_ten(cart: Cart, quantity) -> None:
    assert code(await cart.put(KEM_S, quantity)) == (422, "VALIDATION_ERROR")
    assert await cart.quantities() == {}


@pytest.mark.parametrize(
    ("variant", "quantity", "expected"),
    [
        (UNKNOWN, 1, (404, "NOT_FOUND")),
        (SECRET, 1, (409, "PRODUCT_UNAVAILABLE")),
        (KEM_M, 1, (409, "OUT_OF_STOCK")),  # UC06 1a
        (PANTS, 1, (409, "OUT_OF_STOCK")),
        (DEN_S, 3, (409, "OUT_OF_STOCK")),
    ],
)
async def test_pac07_what_cannot_be_put(cart: Cart, variant, quantity: int, expected) -> None:
    assert code(await cart.put(variant, quantity)) == expected
    assert await cart.quantities() == {}


async def test_pac07_a_line_above_the_stock_is_warned_and_can_only_go_down(cart: Cart) -> None:
    await cart.put(DEN_S, 2)
    await cart.shop.sql(f"UPDATE core.cart_items SET quantity = 5 WHERE variant_id = '{DEN_S}'")

    [line] = (await cart.get()).json()["items"]
    lowered = await cart.put(DEN_S, 4)
    raised = await cart.put(DEN_S, 5)

    assert (line["in_stock"], line["available"], line["purchasable"]) == (False, 2, True)
    assert lowered.status_code == 200, lowered.text
    assert code(raised) == (409, "OUT_OF_STOCK")
    assert await cart.quantities() == {str(DEN_S): 4}


async def test_pac07_a_sold_out_line_can_be_lowered_but_not_raised(cart: Cart) -> None:
    await cart.put(DEN_S, 2)
    await cart.shop.sql(f"UPDATE core.product_variants SET stock = 0 WHERE id = '{DEN_S}'")

    [line] = (await cart.get()).json()["items"]

    assert (line["in_stock"], line["available"], line["unit_price"]) == (False, 0, 300_000)
    assert (await cart.put(DEN_S, 1)).status_code == 200
    assert code(await cart.put(DEN_S, 2)) == (409, "OUT_OF_STOCK")


async def test_pac07_a_product_hidden_later_is_shown_without_a_price(cart: Cart) -> None:
    await cart.put(KEM_S, 1)
    await cart.put(BAG, 2)
    await cart.shop.sql("UPDATE core.products SET status = 'HIDDEN' WHERE slug = 'nora-bag'")

    body = (await cart.get()).json()

    bag = next(i for i in body["items"] if i["product_slug"] == "nora-bag")
    # The list price stays; nothing can be paid for it.
    assert (bag["purchasable"], bag["unit_price"], bag["original_price"]) == (False, None, 500_000)
    assert body["subtotal"] == 300_000  # counts purchasable lines only
    assert code(await cart.put(BAG, 1)) == (409, "PRODUCT_UNAVAILABLE")
    assert (await cart.delete(BAG)).status_code == 200


async def test_pac07_delete_answers_the_cart_even_without_the_line(cart: Cart) -> None:
    await cart.put(KEM_S, 1)
    await cart.put(BAG, 1)

    removed = await cart.delete(KEM_S)
    absent = await cart.delete(KEM_S)

    assert removed.status_code == 200
    assert [i["product_slug"] for i in removed.json()["items"]] == ["nora-bag"]
    assert (absent.status_code, absent.json()) == (200, removed.json())


async def test_pac07_carts_are_private(cart: Cart) -> None:
    await cart.put(KEM_S, 2)
    other = await cart.other_customer()

    await cart.put(BAG, 1, headers=other)
    await cart.client.delete(f"{CART}/items/{KEM_S}", headers=other)

    assert await cart.quantities() == {str(KEM_S): 2}
    assert await cart.quantities(other) == {str(BAG): 1}


async def test_pac07_customers_only(cart: Cart) -> None:
    await cart.shop.register(email="hoa@example.com")
    await cart.shop.sql("UPDATE core.users SET role = 'STAFF' WHERE email = 'hoa@example.com'")
    staff, _ = await cart.shop.session("hoa@example.com")

    assert code(await cart.get(staff)) == (403, "FORBIDDEN")
    assert code(await cart.put(KEM_S, 1, headers=staff)) == (403, "FORBIDDEN")
    assert code(await cart.merge([(KEM_S, 1)], headers=staff)) == (403, "FORBIDDEN")
    assert code(await cart.client.get(CART)) == (401, "UNAUTHENTICATED")
    assert code(await cart.client.delete(f"{CART}/items/{KEM_S}")) == (401, "UNAUTHENTICATED")


# --------------------------------------------------------------------------- PAC-08 merge


async def test_pac08_merge_sums_duplicates_and_existing_lines(cart: Cart) -> None:
    await cart.put(KEM_S, 2)

    response = await cart.merge([(KEM_S, 3), (BAG, 1), (KEM_S, 4)])

    assert response.status_code == 200, response.text
    assert response.json()["skipped"] == []
    assert {i["variant_id"]: i["quantity"] for i in response.json()["items"]} == {
        str(KEM_S): 9,
        str(BAG): 1,
    }
    assert response.json()["subtotal"] == 9 * 300_000 + 500_000


async def test_pac08_merge_caps_a_line_at_ten(cart: Cart) -> None:
    await cart.put(KEM_S, 5)

    response = await cart.merge([(KEM_S, 10), (BAG, 7), (BAG, 7)])

    assert await cart.quantities() == {str(KEM_S): 10, str(BAG): 10}
    assert response.json()["skipped"] == []


async def test_pac08_unknown_and_hidden_are_skipped_sold_out_is_kept(cart: Cart) -> None:
    response = await cart.merge([(UNKNOWN, 1), (SECRET, 2), (PANTS, 1), (UNKNOWN, 3)])

    assert response.status_code == 200, response.text
    assert response.json()["skipped"] == [
        {"variant_id": str(UNKNOWN), "reason": "NOT_FOUND"},
        {"variant_id": str(SECRET), "reason": "PRODUCT_UNAVAILABLE"},
    ]
    [line] = response.json()["items"]
    assert (line["variant_id"], line["in_stock"], line["available"]) == (str(PANTS), False, 0)


async def test_pac08_the_same_key_answers_the_first_result(cart: Cart) -> None:
    key = str(uuid.uuid4())

    first = await cart.merge([(KEM_S, 2), (UNKNOWN, 1)], key=key)
    again = await cart.merge([(KEM_S, 2), (UNKNOWN, 1)], key=key)

    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    assert await cart.quantities() == {str(KEM_S): 2}
    assert await cart.shop.redis.ttl(f"core:idem:cart-merge:{await user_id(cart)}:{key}") > 0


async def test_pac08_a_key_belongs_to_its_customer(cart: Cart) -> None:
    key = str(uuid.uuid4())
    other = await cart.other_customer()

    await cart.merge([(KEM_S, 2)], key=key)
    theirs = await cart.merge([(BAG, 1)], key=key, headers=other)

    assert {i["product_slug"] for i in theirs.json()["items"]} == {"nora-bag"}


async def test_pac08_merges_with_one_key_at_once_never_lose_the_lines(cart: Cart) -> None:
    """ADR 0025 D6: the answer is saved after the commit, so a repeat that slips in between may
    merge once more (a bounded double count); the lines are never lost."""
    key = str(uuid.uuid4())

    responses = await asyncio.gather(*(cart.merge([(KEM_S, 2)], key=key) for _ in range(3)))

    assert all(r.status_code == 200 for r in responses)
    assert 2 <= (await cart.quantities())[str(KEM_S)] <= 6
    assert await cart.shop.redis.exists(f"core:idem:cart-merge:{await user_id(cart)}:{key}")


async def test_pac08_without_a_key_each_merge_applies(cart: Cart) -> None:
    await cart.merge([(KEM_S, 2)])
    await cart.merge([(KEM_S, 2)])

    assert await cart.quantities() == {str(KEM_S): 4}


async def test_pac08_an_empty_merge_answers_the_cart(cart: Cart) -> None:
    await cart.put(BAG, 1)

    response = await cart.merge([])

    assert response.status_code == 200
    assert response.json()["skipped"] == []
    assert [i["product_slug"] for i in response.json()["items"]] == ["nora-bag"]


@pytest.mark.parametrize(
    "lines",
    [
        [(KEM_S, 0)],
        [(KEM_S, 11)],
        [(uuid.uuid4(), 1) for _ in range(51)],
    ],
)
async def test_pac08_bad_lines_are_refused(cart: Cart, lines) -> None:
    assert code(await cart.merge(lines)) == (422, "VALIDATION_ERROR")
    assert await cart.quantities() == {}


async def test_pac08_fifty_lines_are_accepted(cart: Cart) -> None:
    lines = [(uuid.uuid4(), 1) for _ in range(49)] + [(BAG, 1)]

    response = await cart.merge(lines)

    assert response.status_code == 200, response.text
    assert len(response.json()["skipped"]) == 49


async def test_pac08_a_key_must_be_a_uuid(cart: Cart) -> None:
    assert code(await cart.merge([(KEM_S, 1)], key="not-a-uuid")) == (422, "VALIDATION_ERROR")


async def user_id(cart: Cart) -> str:
    [(found,)] = await cart.shop.sql("SELECT id FROM core.users WHERE email = 'lan@example.com'")
    return str(found)
