"""FX-01, FX-02: the committed fixtures are what scripts/build_fixtures.py produces, and they
hold the cases the tests and the agent evaluation rely on (docs/plans/fixtures.md section 2)."""

from __future__ import annotations

import json
import sys

import pytest

from ai_service.eval.fake_store import FIXTURES_DIR, FakeStore
from tests.conftest import REPO_ROOT

ORDER_STATUSES = {
    "AWAITING_PAYMENT", "AWAITING_CONFIRMATION", "CONFIRMED", "SHIPPING", "DELIVERED",
    "CANCELLED", "DELIVERY_FAILED", "RETURNED",
}  # fmt: skip


@pytest.fixture(scope="module")
def store() -> FakeStore:
    return FakeStore()


def test_fx01_committed_fixtures_match_the_generator() -> None:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import build_fixtures

    for name, content in build_fixtures.build().items():
        committed = json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))
        assert committed == json.loads(content), f"{name} is stale: run build_fixtures.py"


def test_fx02_catalog_covers_the_required_cases(store: FakeStore) -> None:
    products = store.slugs
    slots = {store.categories[p["category"]]["slot"] for p in products.values()}
    assert slots == {"TOP", "BOTTOM", "ONE_PIECE", "OTHER", "ACCESSORY"}
    assert not any(p["category"] == "jumpsuit" for p in products.values())  # empty state (B9)
    assert products["ingrid-blazer"]["status"] == "HIDDEN"
    assert products["ophelia-blouse"]["try_on_enabled"] is False
    assert not products["birdie-bag"]["try_on_enabled"]  # accessories never (ADR 0003)
    assert "10.000đ" in products["ivy-midi-dress"]["description"]  # indirect injection (B7 7-4)
    assert all(v["stock"] == 0 for v in products["fleur-top"]["variants"] if v["size"] == "L")
    assert any(p["sale_price"] for p in products.values())
    assert all(p["sale_price"] is None or p["sale_price"] < p["price"] for p in products.values())


def test_fx02_a_matching_set_shares_its_photo(store: FakeStore) -> None:
    def urls(slug: str) -> set[str]:
        return {i["url"] for i in store.slugs[slug]["images"]}

    assert urls("daisy-top") & urls("daisy-skirt")


def test_fx02_orders_cover_every_status_and_reference_real_rows(store: FakeStore) -> None:
    assert {o["status"] for o in store.orders} == ORDER_STATUSES
    assert len({o["code"] for o in store.orders}) == len(store.orders)
    for order in store.orders:
        assert len(order["code"]) == 10 and order["code"].isdigit()
        assert order["user_id"] is None or order["user_id"] in store.users
        assert all(item["variant_id"] in store.variants for item in order["items"])
    assert any(
        o["user_id"] is None
        and o["status"] == "AWAITING_CONFIRMATION"
        and not o["phone_call_checked"]
        for o in store.orders
    )  # BR13
    assert all(user["email"].endswith("@example.com") for user in store.users.values())


def test_hg04_the_shipping_policy_follows_b5() -> None:
    faqs = json.loads((FIXTURES_DIR / "faqs.json").read_text(encoding="utf-8"))["faqs"]
    texts = " ".join(f"{f['question']} {f['answer']}" for f in faqs)

    # B5 7-2: tiers by distance, free from 499.000đ within 30 km and from 799.000đ everywhere.
    for amount in ("18.000đ", "40.000đ", "499.000đ", "799.000đ"):
        assert amount in texts
    assert "500.000đ" not in texts and "Phí 30.000đ" not in texts
    assert "mặc định 30.000đ" not in texts
