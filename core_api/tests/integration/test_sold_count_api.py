"""`sold_count` on the product shapes (ADR 0038) and `DemoDataService` (`workers seed-demo`)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from tests.integration.orders import API, BAG, DEN_S, KEM_S, Checkout

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.services.demo_data import DEMO_PREFIX, DemoDataService

pytestmark = pytest.mark.integration


async def delivered(checkout: Checkout, lines) -> dict:
    placed = await checkout.placed(lines, email=None, headers=checkout.headers)
    await checkout.set_status(placed["order"]["code"], "DELIVERED")
    return placed["order"]


async def sold(checkout: Checkout) -> tuple[dict[str, int], dict[str, int]]:
    """slug -> sold_count on the list, and on the product pages."""
    cards = (await checkout.client.get(f"{API}/products")).json()["items"]
    in_list = {c["slug"]: c["sold_count"] for c in cards}
    on_page = {}
    for slug in in_list:
        response = await checkout.client.get(f"{API}/products/{slug}")
        on_page[slug] = response.json()["sold_count"]
    return in_list, on_page


async def test_sold_count_is_zero_without_orders(checkout: Checkout) -> None:
    in_list, on_page = await sold(checkout)

    assert in_list == on_page == {"lily-top": 0, "mia-pants": 0, "nora-bag": 0}


async def test_sold_count_counts_only_delivered_quantities(checkout: Checkout) -> None:
    await delivered(checkout, [(KEM_S, 2), (DEN_S, 1)])  # two variants of one product
    await delivered(checkout, [(KEM_S, 1)])
    open_order = await checkout.placed([(BAG, 2)], email=None, headers=checkout.headers)
    cancelled = await checkout.placed([(BAG, 1)], email=None, headers=checkout.headers)
    await checkout.cancel(cancelled["order"]["code"], headers=checkout.headers)
    returned = await delivered(checkout, [(BAG, 1)])
    await checkout.set_status(returned["code"], "RETURNED")
    assert open_order["order"]["code"]

    in_list, on_page = await sold(checkout)

    assert in_list == on_page == {"lily-top": 4, "mia-pants": 0, "nora-bag": 0}


async def test_sold_count_follows_the_order_status(checkout: Checkout) -> None:
    order = await delivered(checkout, [(BAG, 3)])
    assert (await sold(checkout))[1]["nora-bag"] == 3

    await checkout.set_status(order["code"], "RETURNED")

    assert (await sold(checkout))[0]["nora-bag"] == 0


async def demo_numbers(checkout: Checkout) -> tuple[int, int, int]:
    [(customers,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.users WHERE email LIKE '%@demo.mirra.example'"
    )
    [(orders,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.orders WHERE code LIKE :prefix", prefix=f"{DEMO_PREFIX}%"
    )
    [(reviews,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.reviews r JOIN core.orders o ON o.id = r.order_id "
        "WHERE o.code LIKE :prefix",
        prefix=f"{DEMO_PREFIX}%",
    )
    return customers, orders, reviews


async def test_demo_data_adds_ratings_and_sales_and_runs_once(
    checkout: Checkout, sessionmaker
) -> None:
    service = DemoDataService(lambda: SqlAlchemyUnitOfWork(sessionmaker), lambda: datetime.now(UTC))

    first = await service.seed()

    assert first.customers > 0 and first.orders > 0 and first.reviews > 0
    assert await demo_numbers(checkout) == (first.customers, first.orders, first.reviews)
    cards = (await checkout.client.get(f"{API}/products")).json()["items"]
    assert [c["slug"] for c in cards] == ["lily-top", "mia-pants", "nora-bag"]  # hidden stays out
    for card in cards:
        assert card["sold_count"] > 0
        assert card["rating_count"] > 0
        assert 1 <= card["rating_avg"] <= 5
    [(not_delivered,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.orders WHERE code LIKE :p AND status <> 'DELIVERED'",
        p=f"{DEMO_PREFIX}%",
    )
    [(hidden_sold,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.order_items i "
        "JOIN core.product_variants v ON v.id = i.variant_id "
        "JOIN core.products p ON p.id = v.product_id WHERE p.status = 'HIDDEN'"
    )
    assert (not_delivered, hidden_sold) == (0, 0)

    second = await service.seed()

    assert (second.customers, second.orders, second.reviews) == (0, 0, 0)
    assert await demo_numbers(checkout) == (first.customers, first.orders, first.reviews)
