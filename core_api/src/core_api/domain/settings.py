"""SettingSchemaRegistry (B6 3-4 <<domain>>): the business settings of B5 7-2 — a Pydantic
schema, a default and whether the web may read it, per key. Security limits are deployment
constants, not settings.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)


class UnknownSetting(Exception):
    pass


class InvalidSetting(Exception):
    pass


# Strict: "5" or true is not a number.
def _whole(low: int, high: int | None = None) -> Any:
    return Annotated[int, Field(strict=True, ge=low, le=high)]


def _number(low: float, high: float | None = None) -> Any:
    whole = Annotated[int, Field(strict=True, ge=low, le=high)]
    real = Annotated[float, Field(strict=True, ge=low, le=high, allow_inf_nan=False)]
    return whole | real


Count = _whole(0)
Distance = _number(0) | None  # kilometres; None means any distance


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Location(_Record):
    lat: _number(-90, 90)
    lng: _number(-180, 180)


class Tier(_Record):
    max_km: Distance
    fee: Count


class WeightSurcharge(_Record):
    free_grams: Count
    step_grams: _whole(1)
    fee_per_step: Count


class FreeRule(_Record):
    min_subtotal: Count
    max_km: Distance


def _cover_every_distance(tiers: list[Tier]) -> list[Tier]:
    """Increasing distances, closed by one open tier, so every address has a fee."""
    limits = [tier.max_km for tier in tiers[:-1]]
    if tiers[-1].max_km is not None or None in limits or limits != sorted(set(limits)):
        raise ValueError("distances must increase and end with one open tier")
    return tiers


Tiers = Annotated[list[Tier], Field(min_length=1), AfterValidator(_cover_every_distance)]
# `YYYY-MM`, at most 20 characters, as ai_service stores it (plan C10 D13).
Version = Annotated[str, StringConstraints(strict=True, max_length=20, pattern=r"\S")]


def _text(pattern: str, max_length: int) -> Any:
    """A contact channel (ADR 0046): empty means not set, so every pattern also accepts ""."""
    return Annotated[
        str, StringConstraints(strict=True, max_length=max_length, pattern=f"^(?:{pattern})?$")
    ]


_PHONE = r"\+?\d[\d .]{6,18}\d"
Phone = _text(_PHONE, 20)
Zalo = _text(rf"{_PHONE}|https://zalo\.me/\S+", 100)
Email = _text(r"[^@\s]+@[^@\s]+\.[^@\s]+", 100)
Hours = _text(r"[^\x00-\x1f]+", 60)  # one line of text


@dataclass(frozen=True)
class SettingSchema:
    adapter: TypeAdapter[Any]
    default: Any
    public: bool


def _setting(kind: Any, default: Any, *, public: bool = False) -> SettingSchema:
    return SettingSchema(TypeAdapter(kind), default, public)


_SCHEMAS: dict[str, SettingSchema] = {
    "tryon.enabled": _setting(StrictBool, True, public=True),
    "tryon.daily_image_quota": _setting(_whole(0, 50), 5, public=True),
    "tryon.daily_video_quota": _setting(_whole(0, 20), 2, public=True),
    "tryon.terms_version": _setting(Version, "2026-12", public=True),  # plan C10 D1
    "photo.retention_days": _setting(_whole(1, 30), 30, public=True),
    "webcam.enabled": _setting(StrictBool, True, public=True),
    "webcam.session_seconds": _setting(_whole(5, 60), 20, public=True),
    "webcam.daily_sessions": _setting(_whole(0, 5), 1, public=True),
    "webcam.budget_seconds": _setting(Count, 250),
    "ai.budget_usd_month": _setting(_number(0), 100),
    "chat.guest_session_limit": _setting(Count, 20, public=True),
    "chat.customer_daily_limit": _setting(Count, 50, public=True),
    "chat.staff_daily_limit": _setting(Count, 200),
    "chat.action_ttl_minutes": _setting(_whole(1, 60), 10),
    "chat.conversation_idle_days": _setting(_whole(1, 90), 7),
    "inventory.low_stock_threshold": _setting(Count, 3),
    "order.payment_timeout_minutes": _setting(_whole(5, 60), 15, public=True),
    "order.guest_link_days": _setting(_whole(1, 30), 7),
    # An approximate centre of Hoang Mai until the owner gives the point (plan C2 D4).
    "shipping.warehouse_location": _setting(Location, {"lat": 20.975, "lng": 105.864}),
    "shipping.road_factor": _setting(_number(1, 2), 1.3),
    "shipping.tiers": _setting(
        Tiers,
        [
            {"max_km": 10, "fee": 18_000},
            {"max_km": 30, "fee": 25_000},
            {"max_km": 150, "fee": 30_000},
            {"max_km": 500, "fee": 35_000},
            {"max_km": None, "fee": 40_000},
        ],
    ),
    "shipping.weight_surcharge": _setting(
        WeightSurcharge, {"free_grams": 1000, "step_grams": 500, "fee_per_step": 5000}
    ),
    "shipping.free_rules": _setting(
        list[FreeRule],
        [{"min_subtotal": 499_000, "max_km": 30}, {"min_subtotal": 799_000, "max_km": None}],
        public=True,
    ),
    # The shop's own channels, shown in the chat's "Liên hệ nhân viên" panel (ADR 0046).
    "support.phone": _setting(Phone, "", public=True),
    "support.zalo": _setting(Zalo, "", public=True),
    "support.email": _setting(Email, "", public=True),
    "support.hours": _setting(Hours, "", public=True),
}


class SettingSchemaRegistry:
    def validate(self, key: str, value: Any) -> Any:
        """The value as it is stored. Raises UnknownSetting or InvalidSetting."""
        schema = _SCHEMAS.get(key)
        if schema is None:
            raise UnknownSetting(key)
        try:
            parsed = schema.adapter.validate_python(value)
        except ValidationError as exc:
            raise InvalidSetting(f"{key}: {exc.errors()[0]['msg']}") from exc
        return schema.adapter.dump_python(parsed, mode="json")

    def is_public(self, key: str) -> bool:
        schema = _SCHEMAS.get(key)
        return schema is not None and schema.public

    def defaults(self) -> dict[str, Any]:
        return {key: copy.deepcopy(schema.default) for key, schema in _SCHEMAS.items()}

    # ------------------------------------------------------------------ the editor (C9)

    def keys(self) -> list[str]:
        """In the order of B5 7-2."""
        return list(_SCHEMAS)

    def group(self, key: str) -> str:
        """The prefix: `tryon`, `photo`, `shipping`... (A11 groups by it)."""
        return key.split(".", 1)[0]

    def json_schema(self, key: str) -> dict[str, Any]:
        """The value's JSON Schema, from which the web builds its editor (D21)."""
        schema = _SCHEMAS.get(key)
        if schema is None:
            raise UnknownSetting(key)
        return schema.adapter.json_schema()

    def cross_check(self, changes: dict[str, Any], current: dict[str, Any]) -> str | None:
        """Rules across keys, on stored values. D20 (ADR 0029): the terms quote how long photos
        are kept, so raising `photo.retention_days` needs a newer `tryon.terms_version` in the
        same change; lowering it does not. Returns the refusal reason."""
        if RETENTION in changes and changes[RETENTION] > current[RETENTION]:
            terms = changes.get(TERMS_VERSION)
            if terms is None or not terms > current[TERMS_VERSION]:
                return TERMS_BUMP_REQUIRED
        return None


RETENTION = "photo.retention_days"
TERMS_VERSION = "tryon.terms_version"
TERMS_BUMP_REQUIRED = "TERMS_BUMP_REQUIRED"
