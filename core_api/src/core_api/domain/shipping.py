"""Shipping fee (B1 6-3; B6 3-3 `ShippingFeeStrategy`, `DistanceTierStrategy`).

Distance = haversine from the warehouse to the ward centre times the road factor. The fee is the
tier the distance falls in (upper bound included: 10 km is the first tier) plus one step of
surcharge per `step_grams` begun above `free_grams`; a free rule the order meets zeroes the whole
fee (plan C5 rule 2). The limits are the `shipping.*` settings of B5 7-2; GHN would be another
strategy.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from core_api.domain.settings import FreeRule, Location, Tier, WeightSurcharge

GeoPoint = Location  # B6 names
WeightRule = WeightSurcharge
EARTH_RADIUS_KM = 6371.0088


class Ward(Protocol):  # a row of `wards` (B4): the centre of the receiving ward
    lat: float
    lng: float


@dataclass(frozen=True)
class ShippingQuote:
    distance_km: float  # road estimate, one decimal: what the customer sees is what is charged
    fee: int
    free: bool


@dataclass(frozen=True)
class ShippingLimits:
    """The `shipping.*` settings as one value (B5 7-2)."""

    warehouse: GeoPoint
    road_factor: float
    tiers: tuple[Tier, ...]  # increasing `max_km`, the last one open (None)
    weight_rule: WeightRule
    free_rules: tuple[FreeRule, ...]

    @classmethod
    def from_settings(cls, values: Mapping[str, Any]) -> ShippingLimits:
        """From the stored (or default) setting values, e.g. `SettingSchemaRegistry.defaults()`."""
        return cls(
            warehouse=Location.model_validate(values["shipping.warehouse_location"]),
            road_factor=float(values["shipping.road_factor"]),
            tiers=tuple(Tier.model_validate(tier) for tier in values["shipping.tiers"]),
            weight_rule=WeightSurcharge.model_validate(values["shipping.weight_surcharge"]),
            free_rules=tuple(
                FreeRule.model_validate(rule) for rule in values["shipping.free_rules"]
            ),
        )


def haversine_km(a: Ward, b: Ward) -> float:
    """Great-circle distance between two points given in degrees."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lat = lat2 - lat1
    d_lng = math.radians(b.lng - a.lng)
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


class ShippingFeeStrategy(ABC):
    @abstractmethod
    def quote(self, ward: Ward, weight_g: int, subtotal: int) -> ShippingQuote: ...


class DistanceTierStrategy(ShippingFeeStrategy):
    def __init__(self, limits: ShippingLimits) -> None:
        self._limits = limits

    def quote(self, ward: Ward, weight_g: int, subtotal: int) -> ShippingQuote:
        return self.fee_for(self.distance_km(ward), weight_g, subtotal)

    def distance_km(self, ward: Ward) -> float:
        """Road estimate to the ward centre (B1 6-3 step 2), rounded to one decimal."""
        return round(haversine_km(self._limits.warehouse, ward) * self._limits.road_factor, 1)

    def fee_for(self, distance_km: float, weight_g: int, subtotal: int) -> ShippingQuote:
        if distance_km < 0 or weight_g < 0 or subtotal < 0:
            raise ValueError("distance, weight and subtotal are never negative")
        if self._is_free(distance_km, subtotal):
            return ShippingQuote(distance_km, 0, True)
        fee = self._tier_fee(distance_km) + self._weight_surcharge(weight_g)
        return ShippingQuote(distance_km, fee, False)

    def _is_free(self, distance_km: float, subtotal: int) -> bool:
        return any(
            subtotal >= rule.min_subtotal and (rule.max_km is None or distance_km <= rule.max_km)
            for rule in self._limits.free_rules
        )

    def _tier_fee(self, distance_km: float) -> int:
        for tier in sorted(
            self._limits.tiers, key=lambda t: math.inf if t.max_km is None else t.max_km
        ):
            if tier.max_km is None or distance_km <= tier.max_km:
                return tier.fee
        raise ValueError("the tiers leave a distance without a fee")  # the registry forbids this

    def _weight_surcharge(self, weight_g: int) -> int:
        rule = self._limits.weight_rule
        if weight_g <= rule.free_grams:
            return 0
        steps = math.ceil((weight_g - rule.free_grams) / rule.step_grams)
        return steps * rule.fee_per_step
