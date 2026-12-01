"""Calls ai_service makes that core serves only after C3 (docs/plans/c3-agent-on-core.md section
4): fake only. A case moves to the `core` fixture with its milestone, and is then compared as the
catalog is."""

from __future__ import annotations

from typing import Any

import pytest

from tests.catalog_data import order_id, variant_id

pytestmark = pytest.mark.contract

PAGE = {"items", "page", "page_size", "total"}
CART = {"items", "subtotal"}
ORDER = {"code", "status", "items", "shipping_fee", "history"}
TOP_S = variant_id("grace-top", "Trắng", "S")

# milestone, method, path, fixture user, body, keys the answer has at least
CASES: tuple[tuple[str, str, str, str, dict[str, Any] | None, set[str]], ...] = (
    ("C4", "GET", "/cart", "cus_lan", None, CART),
    ("C4", "PUT", f"/cart/items/{TOP_S}", "cus_lan", {"quantity": 1}, CART),
    ("C5", "GET", "/orders", "cus_lan", None, PAGE),
    ("C5", "GET", "/orders/2611030002", "cus_lan", None, ORDER),
    ("C7", "GET", "/admin/orders?status=AWAITING_CONFIRMATION&q=26110300", "staff_hoa", None, PAGE),
    (
        "C7",
        "POST",
        f"/admin/orders/{order_id('2611030002')}/confirm",
        "staff_hoa",
        {},
        ORDER | {"id", "is_guest", "payment", "phone_call_checked"},
    ),
    ("C7", "GET", "/admin/inventory?low_stock=true", "staff_hoa", None, PAGE),
    (
        "C9",
        "GET",
        "/admin/reports/summary?from=2026-11-01&to=2026-11-30",
        "admin_minh",
        None,
        {"from", "to", "revenue", "orders_by_status", "top_products"},
    ),
)


@pytest.mark.parametrize(
    ("milestone", "method", "path", "user", "body", "keys"),
    CASES,
    ids=[f"{case[0]}-{case[1]}-{case[2].split('?')[0]}" for case in CASES],
)
async def test_fake_only(fake_core, milestone, method, path, user, body, keys) -> None:
    answer = await fake_core.request(method, path, fake_core.token_for(user), body)

    assert keys <= set(answer), f"{milestone}: {sorted(answer)}"
