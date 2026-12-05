"""CON-23, CON-25, CON-26: the admin report the `sales_report` tool reads, settings changes
reaching ai_service, and core calling ai's usage API (plan c9 sections 2, 6 and 7; ADR 0030).

CON-25 and CON-26 need a running core with its event stream and an ai_service core can call:
scripts/contract_core.py starts both and hands the tests `CONTRACT_AI_URL` and
`CONTRACT_REDIS_URL`. They run on the real core only and are skipped on the fake half, with that
reason; on the real half a missing variable fails the case rather than skipping it.
"""

from __future__ import annotations

import os
from collections import Counter
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from redis.asyncio import Redis

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.contract.targets import AI_URL_VAR, KEY_VAR, REDIS_VAR

pytestmark = pytest.mark.contract

WINDOW = {"from": "2026-11-01", "to": "2026-11-29"}  # the fixture orders (the mutable ones later)
REPORT_KEYS = {
    "from", "to", "revenue", "order_count", "delivered_count", "aov", "orders_by_status",
    "revenue_by_day", "top_products", "ai", "tryon_conversion",
}  # fmt: skip
TOP_KEYS = {"product_id", "slug", "product_name", "quantity", "revenue"}
AI_KEYS = {"tryon_jobs", "webcam_seconds", "conversations", "costs", "by_day", "budget"}
SETTING = "chat.customer_daily_limit"
SETTINGS_STREAM = "mirra:events:settings"  # B5 6-2, as ai's SettingsConsumer reads it
REAL_ONLY = (
    "needs the real core's event stream and a running ai_service (scripts/contract_core.py starts "
    "both); the fake core models neither"
)


async def summary(core: CoreApiClient, token: str | None, **params: str) -> dict[str, Any]:
    return await core.request("GET", f"/admin/reports/summary?{urlencode(params)}", token)


async def refused(call) -> str:
    with pytest.raises(AppError) as caught:
        await call
    return caught.value.code


def comparable_report(report: dict[str, Any]) -> dict[str, Any]:
    """What both cores must agree on: everything but the AI figures (null without ai_service)
    and the tail of the top list (the tool shows 5; ties beyond them may differ)."""
    return {
        **{k: v for k, v in report.items() if k not in ("ai", "tryon_conversion", "top_products")},
        "top_products": report["top_products"][:5],
    }


# --------------------------------------------------------------------------- CON-23


async def test_con23_the_summary_of_the_fixture_window(core, sign_in, reference) -> None:
    answer = await summary(core, await sign_in("admin_minh"), **WINDOW)
    expected = await summary(reference, reference.token_for("admin_minh"), **WINDOW)

    assert set(answer) == REPORT_KEYS
    assert comparable_report(answer) == comparable_report(expected)
    for key in ("revenue", "order_count", "delivered_count", "aov"):
        assert type(answer[key]) is int, key
    assert all(type(count) is int for count in answer["orders_by_status"].values())
    assert all(set(product) == TOP_KEYS for product in answer["top_products"])
    assert answer["ai"] is None or set(answer["ai"]) >= AI_KEYS
    assert answer["tryon_conversion"] is None or set(answer["tryon_conversion"]) == {
        "tried", "bought", "rate",
    }  # fmt: skip


async def test_con23_the_figures_of_the_fixture_orders(core, sign_in, reference) -> None:
    answer = await summary(core, await sign_in("admin_minh"), **WINDOW)

    orders = reference.store.orders  # all eleven fixture orders fall in the window
    delivered = [o for o in orders if o["status"] == "DELIVERED"]
    revenue = sum(
        sum(i["unit_price"] * i["quantity"] for i in o["items"]) + o["shipping_fee"]
        for o in delivered
    )
    assert (answer["revenue"], answer["order_count"], answer["delivered_count"]) == (
        revenue,
        len(orders),
        len(delivered),
    )
    assert answer["aov"] == round(revenue / len(delivered))
    assert answer["orders_by_status"] == dict(Counter(o["status"] for o in orders))
    first = answer["top_products"][0]
    assert (first["slug"], first["product_name"]) == ("grace-top", "Grace Top")
    assert (first["quantity"], first["revenue"]) == (5, 5 * 370_000)
    assert first["product_id"] == reference.store.slugs["grace-top"]["id"]
    days = answer["revenue_by_day"]
    start = date.fromisoformat(WINDOW["from"])
    assert [d["date"] for d in days] == [(start + timedelta(days=n)).isoformat() for n in range(29)]
    assert sum(d["orders"] for d in days) == len(orders)
    assert sum(d["revenue"] for d in days) == revenue


async def test_con23_roles_and_the_period(core, sign_in) -> None:
    admin = await sign_in("admin_minh")

    assert await refused(summary(core, await sign_in("staff_hoa"), **WINDOW)) == "FORBIDDEN"
    assert await refused(summary(core, None, **WINDOW)) == "UNAUTHENTICATED"
    year_and_a_day = {"from": "2025-01-01", "to": "2026-01-02"}  # 367 Vietnam days
    assert await refused(summary(core, admin, **year_and_a_day)) == "VALIDATION_ERROR"
    assert await refused(summary(core, admin, **{"from": "2026-11-02", "to": "2026-11-01"})) == (
        "VALIDATION_ERROR"
    )


# --------------------------------------------------------------------------- CON-25


def real_only(core: CoreApiClient, variable: str) -> str:
    if isinstance(core, FakeCoreApiClient):
        pytest.skip(REAL_ONLY)
    value = os.environ.get(variable)
    if not value:
        pytest.fail(f"{variable} is not set: scripts/contract_core.py sets it for the real core")
    return value


async def test_con25_a_settings_change_reaches_ai_and_the_stream(core, sign_in) -> None:
    redis_url = real_only(core, REDIS_VAR)
    admin = await sign_in("admin_minh")
    listed = await core.request("GET", "/admin/settings", admin)
    [setting] = [s for s in listed["items"] if s["key"] == SETTING]
    before = setting["value"]
    changed = before + 1
    try:
        answer = await core.request("PUT", f"/admin/settings/{SETTING}", admin, {"value": changed})

        assert (answer["key"], answer["value"], answer["changed"]) == (SETTING, changed, True)
        seen = (await core.internal("/internal/v1/settings", {}))["settings"][SETTING]
        assert seen == changed  # what CoreSettingsProvider reads (after its 60 s cache)
        redis = Redis.from_url(redis_url, decode_responses=True)
        try:
            [(_id, fields)] = await redis.xrevrange(SETTINGS_STREAM, count=1)
        finally:
            await redis.aclose()
        assert fields.get("type") == "settings.updated", fields
        assert SETTING in fields.get("data", ""), fields  # the key ai's SettingsConsumer logs
    finally:
        await core.request("PUT", f"/admin/settings/{SETTING}", admin, {"value": before})
    restored = (await core.internal("/internal/v1/settings", {}))["settings"][SETTING]
    assert restored == before


# --------------------------------------------------------------------------- CON-26


async def test_con26_core_calls_ai_with_its_key(core, sign_in) -> None:
    ai_url = real_only(core, AI_URL_VAR)

    answer = await summary(core, await sign_in("admin_minh"), **WINDOW)

    # ai_service answered core: the figures are there, so the key core sent was accepted.
    assert answer["ai"] is not None and set(answer["ai"]) >= AI_KEYS
    key = {"X-Service-Key": os.environ[KEY_VAR]}  # what core was given for this run
    async with httpx.AsyncClient(base_url=ai_url, timeout=15) as client:
        right = await client.get("/internal/v1/usage/summary", params=WINDOW, headers=key)
        wrong = await client.get(
            "/internal/v1/usage/summary", params=WINDOW, headers={"X-Service-Key": "not-the-key"}
        )
        missing = await client.get("/internal/v1/usage/summary", params=WINDOW)

    assert right.status_code == 200, right.text
    assert set(right.json()) >= AI_KEYS | {"tryon_pairs"}
    assert isinstance(right.json()["tryon_pairs"], list)
    assert (wrong.status_code, wrong.json()["code"]) == (401, "UNAUTHENTICATED")
    assert (missing.status_code, missing.json()["code"]) == (401, "UNAUTHENTICATED")
