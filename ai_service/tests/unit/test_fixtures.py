"""FX-01, FX-02: the committed fixtures are what scripts/build_fixtures.py produces, and they
hold the cases the tests and the agent evaluation rely on (docs/plans/fixtures.md section 2)."""

from __future__ import annotations

import json
import sys
import zipfile

import pytest

from ai_service.eval.fake_orders import phone_checked
from ai_service.eval.fake_store import FIXTURES_DIR, FakeStore
from tests.catalog_data import user_id
from tests.conftest import REPO_ROOT

SEED_ZIP = REPO_ROOT / "ai_service" / "data" / "seed" / "mirra-data.zip"
STAFF_STATUSES = {"CONFIRMED", "SHIPPING", "DELIVERED", "DELIVERY_FAILED", "RETURNED"}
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


def test_fx02_every_image_shows_its_own_products_photo(store: FakeStore) -> None:
    # Different photos of the seed share a source file name, so names do not identify them.
    with zipfile.ZipFile(SEED_ZIP) as archive:
        catalog = json.loads(archive.read("mirra-data/catalog.json").decode("utf-8"))
        own = {p["slug"]: [i["file"] for i in p["images"]] for p in catalog["products"]}
        for slug, product in store.slugs.items():
            shown = ["images/" + i["url"].split("/products/", 1)[1] for i in product["images"]]
            for key, file in zip(shown, own[slug], strict=True):
                photo = archive.read(f"mirra-data/{file}")
                assert archive.read(f"mirra-data/{key}") == photo, f"{slug} shows {key}"


def test_fx02_orders_cover_every_status_and_reference_real_rows(store: FakeStore) -> None:
    assert {o["status"] for o in store.orders} == ORDER_STATUSES
    assert len({o["code"] for o in store.orders}) == len(store.orders)
    for order in store.orders:
        assert len(order["code"]) == 10 and order["code"].isdigit()
        assert order["user_id"] is None or order["user_id"] in store.users
        assert all(item["variant_id"] in store.variants for item in order["items"])
    assert any(
        o["user_id"] is None and o["status"] == "AWAITING_CONFIRMATION" and not phone_checked(o)
        for o in store.orders
    )  # BR13: a guest COD order nobody has phoned yet
    assert all("phone_call_checked" not in o for o in store.orders)  # derived (ADR 0027)
    assert all(user["email"].endswith("@example.com") for user in store.users.values())


def test_fx02_orders_hold_what_the_core_tables_hold(store: FakeStore) -> None:
    """Plan c5 section 6, ADR 0025 D5: B4 column names, a real ward, a payment of the total and a
    history that ends in the order's status, so scripts/contract_core.py can insert the orders."""
    for order in store.orders:
        assert order["street"] and len(order["ward_code"]) == 5 and order["ward_code"].isdigit()
        assert order["ward_name"].startswith(("Phường", "Xã")) and order["province_name"]
        payment = order["payment"]
        assert set(payment) == {
            "id", "method", "status", "amount", "paid_at", "gateway_ref", "txn_id",
            "refund_txn_ref", "refunded_at",
        }  # fmt: skip
        goods = sum(i["unit_price"] * i["quantity"] for i in order["items"])
        assert payment["amount"] == goods + order["shipping_fee"]
        assert (payment["paid_at"] is None) is (payment["status"] == "UNPAID")
        assert (payment["gateway_ref"] is None) is (payment["method"] == "COD")
        unpaid_or_cod = payment["paid_at"] is None or payment["method"] == "COD"
        assert (payment["txn_id"] is None) is unpaid_or_cod
        history = order["history"]
        assert all(set(h) == {"status", "created_at", "note", "actor"} for h in history)
        staff = {"id": user_id("staff_hoa"), "full_name": "Phạm Thị Hoa", "role": "STAFF"}
        for row in history:  # staff rows name the fixture staff member, the others nobody
            staff_row = row["status"] in STAFF_STATUSES
            assert row["actor"] == (staff if staff_row else None)
        assert [h["created_at"] for h in history] == sorted(h["created_at"] for h in history)
        assert history[0]["created_at"] == order["created_at"]
        assert history[-1]["status"] == order["status"]
        assert (history[0]["status"] == "AWAITING_PAYMENT") is (payment["method"] == "VIETQR")
    assert any(h["note"] for o in store.orders for h in o["history"])
    assert len({o["payment"]["id"] for o in store.orders}) == len(store.orders)


def test_fx02_the_mutable_orders_are_not_loaded_but_match_the_fixture_orders(store) -> None:
    """Roadmap C7: `mutable_orders.json` is for the staff contract cases only."""
    mutable = json.loads((FIXTURES_DIR / "mutable_orders.json").read_text(encoding="utf-8"))
    codes = {o["code"] for o in mutable["orders"]}
    assert codes and codes.isdisjoint(o["code"] for o in store.orders)
    assert all(o["user_id"] is None for o in mutable["orders"])  # guests: in no customer's list
    assert all(set(o) == set(store.orders[0]) for o in mutable["orders"])
    assert any(o["payment"]["status"] == "REFUND_REQUIRED" for o in mutable["orders"])


def test_hg04_the_shipping_policy_follows_b5() -> None:
    faqs = json.loads((FIXTURES_DIR / "faqs.json").read_text(encoding="utf-8"))["faqs"]
    texts = " ".join(f"{f['question']} {f['answer']}" for f in faqs)

    # B5 7-2: tiers by distance, free from 499.000đ within 30 km and from 799.000đ everywhere.
    for amount in ("18.000đ", "40.000đ", "499.000đ", "799.000đ"):
        assert amount in texts
    assert "500.000đ" not in texts and "Phí 30.000đ" not in texts
    assert "mặc định 30.000đ" not in texts
