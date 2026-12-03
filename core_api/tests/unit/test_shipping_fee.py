"""ORD-02: DistanceTierStrategy (B1 6-3; plan C5 rule 2): the B9 cases C1-C5, the boundaries and
the limits read from the settings registry defaults."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from core_api.domain.settings import SettingSchemaRegistry
from core_api.domain.shipping import (
    DistanceTierStrategy,
    ShippingLimits,
    ShippingQuote,
    haversine_km,
)

LIMITS = ShippingLimits.from_settings(SettingSchemaRegistry().defaults())
STRATEGY = DistanceTierStrategy(LIMITS)
CHEAP = 200_000  # below every free rule


@dataclass(frozen=True)
class Point:
    lat: float
    lng: float


def fee(distance_km: float, weight_g: int = 500, subtotal: int = CHEAP) -> int:
    return STRATEGY.fee_for(distance_km, weight_g, subtotal).fee


# --------------------------------------------------------------------------- B9 C1-C5


def test_ord02_c1_near_the_warehouse_under_a_kilo() -> None:
    assert STRATEGY.fee_for(8, 800, CHEAP) == ShippingQuote(8, 18_000, False)


def test_ord02_c2_third_tier_plus_two_weight_steps() -> None:
    assert STRATEGY.fee_for(35, 1600, CHEAP) == ShippingQuote(35, 30_000 + 2 * 5_000, False)


def test_ord02_c3_free_from_499k_within_30_km() -> None:
    assert STRATEGY.fee_for(25, 500, 520_000) == ShippingQuote(25, 0, True)


def test_ord02_c4_520k_beyond_30_km_pays_the_tier() -> None:
    assert STRATEGY.fee_for(60, 500, 520_000) == ShippingQuote(60, 30_000, False)


def test_ord02_c5_free_from_799k_at_any_distance() -> None:
    assert STRATEGY.fee_for(600, 500, 820_000) == ShippingQuote(600, 0, True)


def test_ord02_the_b1_example() -> None:
    # B1 6-3: two items, 1.4 kg, 420,000 d, about 80 km -> 30,000 + 5,000.
    assert fee(80, 1400, 420_000) == 35_000


# --------------------------------------------------------------------------- boundaries


@pytest.mark.parametrize(
    ("distance_km", "expected"),
    [
        (0, 18_000),
        (10.0, 18_000),  # upper bound included
        (10.1, 25_000),
        (30.0, 25_000),
        (30.1, 30_000),
        (150.0, 30_000),
        (500.0, 35_000),
        (500.1, 40_000),
        (2000, 40_000),  # the open tier
    ],
)
def test_ord02_tiers_include_their_upper_bound(distance_km: float, expected: int) -> None:
    assert fee(distance_km) == expected


@pytest.mark.parametrize(
    ("weight_g", "surcharge"),
    [(0, 0), (999, 0), (1000, 0), (1001, 5_000), (1500, 5_000), (1501, 10_000), (3000, 20_000)],
)
def test_ord02_every_half_kilo_begun_above_one_kilo_costs_a_step(
    weight_g: int, surcharge: int
) -> None:
    assert fee(8, weight_g) == 18_000 + surcharge


@pytest.mark.parametrize(
    ("distance_km", "subtotal", "free"),
    [
        (30.0, 499_000, True),  # both bounds included
        (30.1, 499_000, False),
        (30.0, 498_999, False),
        (30.1, 799_000, True),
        (5000, 799_000, True),
        (5000, 798_999, False),
    ],
)
def test_ord02_free_rules_at_their_bounds(distance_km: float, subtotal: int, free: bool) -> None:
    quote = STRATEGY.fee_for(distance_km, 500, subtotal)

    assert quote.free is free
    assert (quote.fee == 0) is free


def test_ord02_free_shipping_zeroes_the_weight_surcharge_too() -> None:
    # Plan C5 rule 2: "mien phi ship" is the whole fee.
    assert STRATEGY.fee_for(25, 2600, 520_000) == ShippingQuote(25, 0, True)


def test_ord02_negative_inputs_are_a_programming_error() -> None:
    with pytest.raises(ValueError):
        STRATEGY.fee_for(-1, 500, CHEAP)
    with pytest.raises(ValueError):
        STRATEGY.fee_for(1, -1, CHEAP)
    with pytest.raises(ValueError):
        STRATEGY.fee_for(1, 500, -1)


# --------------------------------------------------------------------------- distance


def test_ord02_the_warehouse_ward_is_at_zero() -> None:
    warehouse = Point(LIMITS.warehouse.lat, LIMITS.warehouse.lng)

    assert STRATEGY.quote(warehouse, 500, CHEAP) == ShippingQuote(0.0, 18_000, False)


def test_ord02_distance_is_haversine_times_the_road_factor() -> None:
    # One degree of latitude is 111.19 km as the crow flies; 1.3 of that by road (B1 6-3).
    one_degree_north = Point(LIMITS.warehouse.lat + 1, LIMITS.warehouse.lng)

    assert haversine_km(LIMITS.warehouse, one_degree_north) == pytest.approx(111.19, abs=0.01)
    assert LIMITS.road_factor == 1.3
    quote = STRATEGY.quote(one_degree_north, 500, CHEAP)
    assert quote.distance_km == pytest.approx(144.6, abs=0.05)
    assert (quote.fee, quote.free) == (30_000, False)


def test_ord02_a_quote_rounds_the_distance_to_one_decimal() -> None:
    nearby = Point(LIMITS.warehouse.lat + 0.0123, LIMITS.warehouse.lng + 0.0123)

    distance = STRATEGY.distance_km(nearby)
    assert distance == round(distance, 1)
    assert 0 < distance < 10


# --------------------------------------------------------------------------- settings


def test_ord02_the_limits_are_the_defaults_of_b5_7_2() -> None:
    assert [(t.max_km, t.fee) for t in LIMITS.tiers] == [
        (10, 18_000),
        (30, 25_000),
        (150, 30_000),
        (500, 35_000),
        (None, 40_000),
    ]
    assert (LIMITS.weight_rule.free_grams, LIMITS.weight_rule.step_grams) == (1000, 500)
    assert LIMITS.weight_rule.fee_per_step == 5000
    assert [(r.min_subtotal, r.max_km) for r in LIMITS.free_rules] == [
        (499_000, 30),
        (799_000, None),
    ]


def test_ord02_changed_settings_change_the_quote() -> None:
    values = SettingSchemaRegistry().defaults() | {
        "shipping.road_factor": 1,
        "shipping.tiers": [{"max_km": None, "fee": 12_000}],
        "shipping.free_rules": [],
    }
    strategy = DistanceTierStrategy(ShippingLimits.from_settings(values))

    assert strategy.fee_for(600, 500, 1_000_000) == ShippingQuote(600, 12_000, False)
    one_degree_north = Point(LIMITS.warehouse.lat + 1, LIMITS.warehouse.lng)
    assert strategy.distance_km(one_degree_north) == pytest.approx(111.2, abs=0.05)
