"""`sold_count` on the product shapes (ADR 0038) and `DemoDataService` (`workers seed-demo`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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
    [(hidden_sold,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.order_items i "
        "JOIN core.product_variants v ON v.id = i.variant_id "
        "JOIN core.products p ON p.id = v.product_id WHERE p.status = 'HIDDEN'"
    )
    assert hidden_sold == 0

    second = await service.seed()

    assert (second.customers, second.orders, second.reviews) == (0, 0, 0)
    assert await demo_numbers(checkout) == (first.customers, first.orders, first.reviews)


async def demo_orders(checkout: Checkout, where: str = "") -> list[tuple]:
    """(status, placed, payment status, method) of the demo orders."""
    return await checkout.shop.sql(
        "SELECT o.status, o.created_at, p.status, p.method FROM core.orders o "
        f"JOIN core.payments p ON p.order_id = o.id WHERE o.code LIKE :p {where}",
        p=f"{DEMO_PREFIX}%",
    )


async def taken_and_open(checkout: Checkout) -> tuple[int, int]:
    """Units the ledger says the demo orders took, and units on the orders that hold stock."""
    [(taken,)] = await checkout.shop.sql(
        "SELECT coalesce(-sum(l.delta), 0) FROM core.inventory_ledger l "
        "JOIN core.orders o ON o.id = l.order_id WHERE o.code LIKE :p",
        p=f"{DEMO_PREFIX}%",
    )
    [(open_units,)] = await checkout.shop.sql(
        "SELECT coalesce(sum(i.quantity), 0) FROM core.order_items i "
        "JOIN core.orders o ON o.id = i.order_id WHERE o.code LIKE :p AND o.status IN "
        "('AWAITING_CONFIRMATION', 'CONFIRMED', 'SHIPPING', 'DELIVERY_FAILED')",
        p=f"{DEMO_PREFIX}%",
    )
    return taken, open_units


async def test_demo_data_reaches_today_and_a_later_run_fills_the_days_since(
    checkout: Checkout, sessionmaker
) -> None:
    """ADR 0052: orders until now in the statuses staff work with, whose stock is taken; a run
    ten days later adds those days and delivers what was still open."""
    now = datetime.now(UTC)
    clock = [now]
    service = DemoDataService(lambda: SqlAlchemyUnitOfWork(sessionmaker), lambda: clock[0])
    await checkout.shop.sql("UPDATE core.product_variants SET stock = 60")

    await service.seed()

    rows = await demo_orders(checkout)
    assert now - timedelta(minutes=10) < max(placed for _, placed, _, _ in rows) < now
    assert {placed.date() for _, placed, _, _ in rows} >= {
        (now - timedelta(days=n)).date() for n in range(2, 7)
    }
    assert "AWAITING_CONFIRMATION" in {status for status, _, _, _ in rows}
    for status, _, payment, method in rows:
        if status == "DELIVERED":
            assert payment == "PAID"
        elif method == "COD":
            assert payment == "UNPAID"
        elif status in ("CANCELLED", "RETURNED"):
            assert payment in ("REFUND_REQUIRED", "REFUNDED")
        else:
            assert payment == "PAID"
    taken, open_units = await taken_and_open(checkout)
    assert taken == open_units > 0
    [(steps_ahead,)] = await checkout.shop.sql(
        "SELECT count(*) FROM core.order_status_history h JOIN core.orders o "
        "ON o.id = h.order_id WHERE h.created_at > :now OR h.created_at < o.created_at",
        now=now,
    )
    assert steps_ahead == 0

    clock[0] = later = now + timedelta(days=10)
    second = await service.seed()

    assert second.orders > 0 and second.settled > 0
    open_since = [
        placed
        for status, placed, _, _ in await demo_orders(checkout)
        if status in ("AWAITING_CONFIRMATION", "CONFIRMED", "SHIPPING")
    ]
    assert min(open_since) >= later - timedelta(days=4)
    third = await service.seed()
    assert (third.orders, third.settled) == (0, 0)


async def test_open_demo_orders_take_their_stock_and_empty_no_variant(
    checkout: Checkout, sessionmaker
) -> None:
    await checkout.shop.sql("UPDATE core.product_variants SET stock = 60")
    service = DemoDataService(lambda: SqlAlchemyUnitOfWork(sessionmaker), lambda: datetime.now(UTC))
    await service.seed()
    [(low,)] = await checkout.shop.sql("SELECT min(stock) FROM core.product_variants")
    assert low >= 5

    [(total, held)] = await checkout.shop.sql(
        "SELECT (SELECT sum(stock) FROM core.product_variants), "
        "(SELECT -sum(delta) FROM core.inventory_ledger WHERE order_id IS NOT NULL)"
    )
    [(variants,)] = await checkout.shop.sql("SELECT count(*) FROM core.product_variants")
    assert total + held == variants * 60
