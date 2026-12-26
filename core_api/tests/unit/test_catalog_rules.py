"""CAT-01, CAT-09 (without services): effective prices, size order, low stock and settings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from core_api.domain.catalog import low_stock, size_order
from core_api.domain.pricing import PriceCalculator
from core_api.domain.settings import InvalidSetting, SettingSchemaRegistry, UnknownSetting

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
DAY = timedelta(days=1)


@dataclass(frozen=True)
class Sale:
    sale_price: int
    starts_at: datetime = NOW - DAY
    ends_at: datetime = NOW + DAY


def price_at(*promotions: Sale, base: int = 500_000, at: datetime = NOW) -> int:
    return PriceCalculator().effective_price(base, list(promotions), at)


# --------------------------------------------------------------------------- CAT-01 prices


def test_cat01_without_a_promotion_the_price_stands() -> None:
    assert price_at() == 500_000


def test_cat01_an_active_promotion_sets_the_price() -> None:
    assert price_at(Sale(400_000)) == 400_000


@pytest.mark.parametrize(
    "sale",
    [Sale(400_000, NOW + DAY, NOW + 2 * DAY), Sale(400_000, NOW - 2 * DAY, NOW - DAY)],
    ids=["future", "expired"],
)
def test_cat01_a_promotion_outside_its_window_is_ignored(sale: Sale) -> None:
    assert price_at(sale) == 500_000


def test_cat01_the_window_includes_its_start_and_excludes_its_end() -> None:
    sale = Sale(400_000, NOW, NOW + DAY)

    assert price_at(sale, at=NOW) == 400_000
    assert price_at(sale, at=NOW + DAY - timedelta(microseconds=1)) == 400_000
    assert price_at(sale, at=NOW + DAY) == 500_000
    assert price_at(sale, at=NOW - timedelta(microseconds=1)) == 500_000


def test_cat01_a_promotion_never_raises_the_price() -> None:
    assert price_at(Sale(600_000)) == 500_000


def test_cat01_the_lowest_of_several_wins() -> None:
    assert (
        price_at(Sale(450_000), Sale(300_000), Sale(100_000, NOW + DAY, NOW + 2 * DAY)) == 300_000
    )


# --------------------------------------------------------------------------- sizes, stock


def test_cat08_sizes_run_from_small_to_large() -> None:
    sizes = ["XL", "39", "Freesize", "S", "35", "L", "M"]

    assert sorted(sizes, key=size_order) == ["S", "M", "L", "XL", "35", "39", "Freesize"]


@pytest.mark.parametrize(("stock", "shown"), [(0, None), (1, 1), (3, 3), (4, None), (20, None)])
def test_cat08_only_a_small_stock_is_shown(stock: int, shown: int | None) -> None:
    assert low_stock(stock, 3) == shown


# --------------------------------------------------------------------------- CAT-09 settings

PUBLIC = {
    "tryon.enabled",
    "tryon.daily_image_quota",
    "tryon.daily_video_quota",
    "tryon.terms_version",
    "photo.retention_days",
    "webcam.enabled",
    "webcam.session_seconds",
    "webcam.daily_sessions",
    "chat.guest_session_limit",
    "chat.customer_daily_limit",
    "order.payment_timeout_minutes",
    "shipping.free_rules",
}
# ADR 0046: the shop's contact channels, public and empty by default.
SUPPORT = {"support.phone", "support.zalo", "support.email", "support.hours"}


def test_cat09_the_23_keys_of_b5_and_4_of_adr_0046_with_valid_defaults() -> None:
    registry = SettingSchemaRegistry()
    defaults = registry.defaults()

    assert len(defaults) == 23 + len(SUPPORT)
    assert set(defaults) >= SUPPORT
    for key, value in defaults.items():
        assert registry.validate(key, value) == value
    assert {key for key in defaults if registry.is_public(key)} == PUBLIC | SUPPORT


def test_cat09_the_defaults_of_b5() -> None:
    defaults = SettingSchemaRegistry().defaults()

    assert defaults["tryon.daily_image_quota"] == 5
    assert defaults["inventory.low_stock_threshold"] == 3
    assert defaults["shipping.tiers"][0] == {"max_km": 10, "fee": 18_000}
    assert defaults["shipping.tiers"][-1] == {"max_km": None, "fee": 40_000}
    assert defaults["shipping.free_rules"] == [
        {"min_subtotal": 499_000, "max_km": 30},
        {"min_subtotal": 799_000, "max_km": None},
    ]


def test_cat09_defaults_cannot_be_changed_by_a_caller() -> None:
    registry = SettingSchemaRegistry()
    registry.defaults()["shipping.tiers"].clear()

    assert registry.defaults()["shipping.tiers"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("tryon.enabled", 1),
        ("tryon.daily_image_quota", True),
        ("tryon.daily_image_quota", 51),
        ("tryon.daily_image_quota", -1),
        ("tryon.daily_image_quota", 2.5),
        ("tryon.terms_version", ""),
        ("tryon.terms_version", 2026),
        ("webcam.session_seconds", 4),
        ("ai.budget_usd_month", "100"),
        ("ai.budget_usd_month", float("nan")),
        ("shipping.road_factor", 2.1),
        ("shipping.warehouse_location", {"lat": 91, "lng": 105}),
        ("shipping.warehouse_location", {"lat": 21}),
        ("shipping.tiers", []),
        ("shipping.tiers", [{"max_km": 10, "fee": 18_000}]),  # no open last tier
        ("shipping.tiers", [{"max_km": None, "fee": 1}, {"max_km": 10, "fee": 2}]),
        (
            "shipping.tiers",
            [{"max_km": 30, "fee": 1}, {"max_km": 10, "fee": 2}, {"max_km": None, "fee": 3}],
        ),
        ("shipping.tiers", [{"max_km": None, "fee": -1}]),
        ("shipping.weight_surcharge", {"free_grams": 0, "step_grams": 0, "fee_per_step": 1}),
        ("shipping.free_rules", [{"min_subtotal": -1, "max_km": None}]),
        ("shipping.free_rules", [{"min_subtotal": 1, "max_km": None, "extra": 1}]),
        ("shipping.free_rules", "free"),
    ],
)
def test_cat09_a_value_of_the_wrong_shape_is_refused(key: str, value: object) -> None:
    with pytest.raises(InvalidSetting):
        SettingSchemaRegistry().validate(key, value)


def test_cat09_free_shipping_may_be_switched_off() -> None:
    SettingSchemaRegistry().validate("shipping.free_rules", [])


def test_cat09_an_unknown_key_is_refused() -> None:
    with pytest.raises(UnknownSetting):
        SettingSchemaRegistry().validate("auth.max_failures", 5)
    assert not SettingSchemaRegistry().is_public("auth.max_failures")
