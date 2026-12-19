"""ADM-05: /admin/reports (B5 3-4, 4-3; UC26; plan C9 rule 6, D16-D18): revenue from delivered
orders only, every Vietnam day of the period, the top products, ai_service's numbers and the
try-on conversion, null when ai_service is down or slow, the CSV file."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from tests.integration.accounts import code
from tests.integration.orders import API, BAG, DEN_S, KEM_S, PANTS, Checkout

from core_api.adapters.ai_usage import FakeAiUsageClient
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.seed import seed_id
from core_api.services.reports import ReportService

pytestmark = pytest.mark.integration

REPORTS = f"{API}/admin/reports"
VIETNAM = timezone(timedelta(hours=7))
PERIOD = {"from": "2026-11-01", "to": "2026-11-03"}
LILY = seed_id("product", "lily-top")
NORA = seed_id("product", "nora-bag")
AI = {
    "start": "2026-11-01",
    "end": "2026-11-03",
    "tryon_jobs": [
        {"kind": "IMAGE", "total": 4, "completed": 3, "failed": 1, "success_rate": 0.75}
    ],
    "webcam_seconds": 40,
    "conversations": [{"role": "CUSTOMER", "count": 2}],
    "costs": [{"feature": "tryon_image", "units": 3, "cost_usd": 0.225}],
    "by_day": [{"date": "2026-11-01", "cost_usd": 0.225}],
    "budget": {"spent_usd": 12.5, "cap_usd": 100.0, "ratio": 0.125, "warning": False},
}


def use_ai(checkout: Checkout, client: FakeAiUsageClient, timeout: float = 3.0) -> None:
    factory = lambda: SqlAlchemyUnitOfWork(checkout.shop.sessionmaker)  # noqa: E731
    checkout.shop.app.state.report_service = ReportService(factory, client, ai_timeout=timeout)


async def at(checkout: Checkout, order: dict, when: datetime, status: str | None = None) -> None:
    await checkout.shop.sql(
        "UPDATE core.orders SET created_at = :t WHERE code = :c", t=when, c=order["code"]
    )
    if status is not None:
        await checkout.set_status(order["code"], status)


async def orders(checkout: Checkout) -> dict[str, dict]:
    """A: delivered on 1 Nov, B: delivered late on 3 Nov (Vietnam time), C: cancelled on 1 Nov,
    D: open, created at the first instant of 4 Nov, after the period."""
    lan = checkout.headers

    async def place(lines) -> dict:
        return (await checkout.placed(lines, email=None, headers=lan))["order"]

    placed = {
        "A": await place([(KEM_S, 2), (BAG, 1)]),
        "B": await place([(KEM_S, 1)]),
        "C": await place([(BAG, 1)]),
        "D": await place([(DEN_S, 1)]),
    }
    await at(checkout, placed["A"], datetime(2026, 11, 1, 10, tzinfo=VIETNAM), "DELIVERED")
    await at(checkout, placed["B"], datetime(2026, 11, 3, 23, 30, tzinfo=VIETNAM), "DELIVERED")
    await at(checkout, placed["C"], datetime(2026, 11, 1, 11, tzinfo=VIETNAM), "CANCELLED")
    await at(checkout, placed["D"], datetime(2026, 11, 4, 0, 0, tzinfo=VIETNAM))
    return placed


async def summary(checkout: Checkout, admin, **params) -> dict:
    response = await checkout.client.get(
        f"{REPORTS}/summary", headers=admin, params=PERIOD | params
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_adm05_sales_from_delivered_orders_over_every_day(checkout: Checkout) -> None:
    placed = await orders(checkout)
    use_ai(checkout, FakeAiUsageClient(None))  # ai_service is down
    admin = await checkout.admin()

    report = await summary(checkout, admin)

    a, b = placed["A"]["total"], placed["B"]["total"]
    assert report == {
        "from": "2026-11-01",
        "to": "2026-11-03",
        "revenue": a + b,  # lines and shipping of delivered orders
        "order_count": 3,
        "delivered_count": 2,
        "aov": round((a + b) / 2),
        "orders_by_status": {"CANCELLED": 1, "DELIVERED": 2},  # present statuses only
        "revenue_by_day": [
            {"date": "2026-11-01", "revenue": a, "orders": 2},
            {"date": "2026-11-02", "revenue": 0, "orders": 0},
            {"date": "2026-11-03", "revenue": b, "orders": 1},
        ],
        "top_products": [
            {
                "product_id": str(LILY),
                "slug": "lily-top",
                "product_name": "Lily Top",
                "quantity": 3,
                "revenue": 900_000,
            },
            {
                "product_id": str(NORA),
                "slug": "nora-bag",
                "product_name": "Nora Bag",
                "quantity": 1,
                "revenue": 500_000,
            },
        ],
        "ai": None,
        "tryon_conversion": None,
    }


async def test_adm05_an_empty_period_has_no_average(checkout: Checkout) -> None:
    use_ai(checkout, FakeAiUsageClient(None))
    admin = await checkout.admin()

    report = await summary(checkout, admin, **{"from": "2020-01-01", "to": "2020-01-01"})

    assert (report["revenue"], report["aov"], report["orders_by_status"]) == (0, None, {})
    assert report["revenue_by_day"] == [{"date": "2020-01-01", "revenue": 0, "orders": 0}]
    assert report["top_products"] == []


async def test_adm05_ai_numbers_and_the_try_on_conversion(checkout: Checkout) -> None:
    await orders(checkout)
    [(lan,)] = await checkout.shop.sql("SELECT id FROM core.users WHERE email = 'lan@example.com'")
    pairs = [
        {  # tried before order A: bought
            "user_id": str(lan),
            "variant_ids": [str(KEM_S)],
            "first_at": "2026-10-30T03:00:00Z",
        },
        {  # order D is after the period
            "user_id": str(lan),
            "variant_ids": [str(DEN_S), str(PANTS)],
            "first_at": "2026-11-01T03:00:00Z",
        },
        {
            "user_id": str(uuid.uuid4()),
            "variant_ids": [str(BAG)],
            "first_at": "2026-11-01T03:00:00Z",
        },
        {  # the bag of order A was bought before this try-on
            "user_id": str(lan),
            "variant_ids": [str(BAG)],
            "first_at": "2026-11-02T03:00:00Z",
        },
    ]
    fake = FakeAiUsageClient(AI | {"tryon_pairs": pairs})
    use_ai(checkout, fake)
    admin = await checkout.admin()

    report = await summary(checkout, admin)

    assert report["ai"] == {key: AI[key] for key in AI if key not in ("start", "end")}
    assert report["tryon_conversion"] == {"tried": 4, "bought": 1, "rate": 0.25}
    assert [(str(s), str(e)) for s, e in fake.calls] == [("2026-11-01", "2026-11-03")]


async def test_adm05_ai_without_pairs_has_no_conversion(checkout: Checkout) -> None:
    use_ai(checkout, FakeAiUsageClient(AI))
    admin = await checkout.admin()

    report = await summary(checkout, admin)

    assert report["ai"]["webcam_seconds"] == 40
    assert report["tryon_conversion"] is None


@pytest.mark.parametrize(
    ("client", "ai_timeout"),
    [
        (FakeAiUsageClient(AI, delay=2.0), 0.2),  # slower than its time
        (FakeAiUsageClient({"tryon_jobs": "many"}), 3.0),  # an answer that is not the contract
    ],
)
async def test_adm05_a_slow_or_odd_ai_service_leaves_ai_null(
    checkout: Checkout, client, ai_timeout
) -> None:
    placed = await orders(checkout)
    use_ai(checkout, client, ai_timeout)
    admin = await checkout.admin()

    started = datetime.now()
    report = await summary(checkout, admin)

    assert datetime.now() - started < timedelta(seconds=1.5)
    assert (report["ai"], report["tryon_conversion"]) == (None, None)
    assert report["revenue"] == placed["A"]["total"] + placed["B"]["total"]  # sales still shown


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-11-03", "to": "2026-11-01"},  # reversed
        {"from": "2025-01-01", "to": "2026-01-02"},  # 367 days
        {"from": "2026-11-01"},
        {"from": "11/01/2026", "to": "2026-11-03"},
    ],
)
async def test_adm05_a_bad_period_is_a_validation_error(checkout: Checkout, params) -> None:
    use_ai(checkout, FakeAiUsageClient(None))
    admin = await checkout.admin()

    for route in ("summary", "export"):
        response = await checkout.client.get(f"{REPORTS}/{route}", headers=admin, params=params)
        assert code(response) == (422, "VALIDATION_ERROR")


async def test_adm05_366_days_and_the_admins_only(checkout: Checkout) -> None:
    use_ai(checkout, FakeAiUsageClient(None))
    admin = await checkout.admin()
    staff = await checkout.staff()

    year = await summary(checkout, admin, **{"from": "2024-01-01", "to": "2024-12-31"})

    assert len(year["revenue_by_day"]) == 366
    for route in ("summary", "export"):
        url = f"{REPORTS}/{route}"
        assert code(await checkout.client.get(url, headers=staff, params=PERIOD)) == (
            403,
            "FORBIDDEN",
        )
        assert code(await checkout.client.get(url, params=PERIOD)) == (401, "UNAUTHENTICATED")


async def test_adm05_the_csv_export(checkout: Checkout) -> None:
    placed = await orders(checkout)
    await checkout.shop.sql(
        "UPDATE core.products SET name = '=HYPERLINK(\"x\")' WHERE id = :p", p=LILY
    )
    use_ai(checkout, FakeAiUsageClient(AI | {"tryon_pairs": []}))
    admin = await checkout.admin()

    response = await checkout.client.get(
        f"{REPORTS}/export", headers=admin, params=PERIOD | {"format": "csv"}
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        'attachment; filename="mirra-bao-cao-2026-11-01_2026-11-03.csv"'
    )
    assert response.content.startswith("﻿".encode())
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    titles = [r[0] for r in rows if len(r) == 1]
    assert titles == [
        "Tổng quan",
        "Đơn theo trạng thái",
        "Doanh thu theo ngày",
        "Sản phẩm bán chạy",
    ]
    revenue = placed["A"]["total"] + placed["B"]["total"]
    assert ["Doanh thu (VND)", str(revenue)] in rows
    assert ["Chi phí AI (USD)", "0.225"] in rows
    assert ["Khách đã thử đồ", "0"] in rows  # the same words as screen A10
    assert ["Tỉ lệ thử đồ rồi mua", ""] in rows  # nothing tried
    assert ["2026-11-02", "0", "0"] in rows
    assert ['\'=HYPERLINK("x")', "lily-top", "3", "900000"] in rows  # never a formula
    bad = await checkout.client.get(
        f"{REPORTS}/export", headers=admin, params=PERIOD | {"format": "xlsx"}
    )
    assert code(bad) == (422, "VALIDATION_ERROR")
