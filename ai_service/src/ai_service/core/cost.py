"""CostRecorder, PriceTable and CostGuard (B6 4-5, 7-2: shared by every AI component, NFR13).

Storage is a Protocol, so this package stays below the repositories that implement it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from ai_service.core.errors import AppError
from ai_service.core.settings_provider import SettingsProvider
from ai_service.domain.chat import VN_TZ

logger = logging.getLogger(__name__)

MILLION = Decimal(1_000_000)
CENT_4 = Decimal("0.0001")  # numeric(10,4)
BUDGET_SETTING = "ai.budget_usd_month"
DEFAULT_BUDGET_USD = Decimal(100)
WARNING_RATIO = Decimal("0.8")


class Feature(StrEnum):
    CHAT = "CHAT"
    GUARDRAIL = "GUARDRAIL"
    TRYON_IMAGE = "TRYON_IMAGE"
    TRYON_VIDEO = "TRYON_VIDEO"
    WEBCAM = "WEBCAM"
    PRODUCT_DRAFT = "PRODUCT_DRAFT"
    EMBEDDING = "EMBEDDING"


# Chat and index sync keep running over budget: cheap, and shopping needs them (B6 4-5).
GATED_FEATURES = frozenset(
    {Feature.TRYON_IMAGE, Feature.TRYON_VIDEO, Feature.WEBCAM, Feature.PRODUCT_DRAFT}
)


@dataclass(frozen=True)
class CostRef:
    """What a cost belongs to: at most one of these (B4 CHECK)."""

    conversation_id: UUID | None = None
    tryon_job_id: UUID | None = None
    webcam_session_id: UUID | None = None


@dataclass(frozen=True)
class CostEntry:
    feature: Feature
    provider: str
    units: int
    cost_usd: Decimal | None
    ref: CostRef


@dataclass(frozen=True)
class TokenPrice:
    """USD per million tokens."""

    input: Decimal
    output: Decimal = Decimal(0)


class PriceTable:
    """Unit prices per `<provider>:<model>`. No price means no cost, never a guess (B6 4-5)."""

    def __init__(
        self,
        tokens: Mapping[str, TokenPrice] | None = None,
        units: Mapping[str, Decimal] | None = None,
    ) -> None:
        self._tokens = dict(tokens or {})
        # USD per image, per second of video or webcam. Converted here, so a price given as a
        # float cannot fail later, while a cost is being recorded.
        self._units = {key: Decimal(str(value)) for key, value in (units or {}).items()}

    def cost(self, provider: str, feature: Feature, units: int) -> Decimal | None:
        if feature in (Feature.CHAT, Feature.GUARDRAIL, Feature.EMBEDDING):
            return self.token_cost(provider, units, 0)
        price = self._units.get(provider)
        return None if price is None else _round(price * units)

    def token_cost(self, provider: str, input_tokens: int, output_tokens: int) -> Decimal | None:
        price = self._tokens.get(provider)
        if price is None:
            return None
        return _round((price.input * input_tokens + price.output * output_tokens) / MILLION)


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT_4, rounding=ROUND_HALF_UP)


class CostStore(Protocol):
    async def add(self, entry: CostEntry) -> None: ...

    async def sum_since(self, start: datetime) -> Decimal: ...


class CostRecorder:
    def __init__(self, store: CostStore, prices: PriceTable) -> None:
        self._store = store
        self._prices = prices

    async def record(
        self,
        feature: Feature,
        provider: str,
        units: int,
        cost_usd: Decimal | None,
        ref: CostRef | None = None,
    ) -> None:
        """Never fails the caller: a lost cost row must not lose the user's answer."""
        entry = CostEntry(feature, provider[:50], units, cost_usd, ref or CostRef())
        try:
            await self._store.add(entry)
        except Exception:
            logger.exception("Could not record the cost of %s by %s", feature, provider)

    async def record_tokens(
        self,
        feature: Feature,
        provider: str,
        input_tokens: int,
        output_tokens: int = 0,
        ref: CostRef | None = None,
    ) -> None:
        cost = self._prices.token_cost(provider, input_tokens, output_tokens)
        await self.record(feature, provider, input_tokens + output_tokens, cost, ref)

    async def record_units(
        self, feature: Feature, provider: str, units: int, ref: CostRef | None = None
    ) -> None:
        cost = self._prices.cost(provider, feature, units)
        await self.record(feature, provider, units, cost, ref)


@dataclass(frozen=True)
class BudgetStatus:
    spent: Decimal
    budget: Decimal

    @property
    def ratio(self) -> Decimal:
        if self.budget <= 0:
            return Decimal(1)
        return self.spent / self.budget

    @property
    def warning(self) -> bool:
        return self.ratio >= WARNING_RATIO

    @property
    def exhausted(self) -> bool:
        return self.spent >= self.budget


class CostGuard:
    def __init__(self, store: CostStore, settings: SettingsProvider) -> None:
        self._store = store
        self._settings = settings

    async def status(self, now: datetime) -> BudgetStatus:
        local = now.astimezone(VN_TZ)
        month_start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        budget = await self._settings.get(BUDGET_SETTING, DEFAULT_BUDGET_USD)
        return BudgetStatus(await self._store.sum_since(month_start), Decimal(str(budget)))

    async def ensure_available(self, feature: Feature, now: datetime) -> None:
        if feature in GATED_FEATURES and (await self.status(now)).exhausted:
            raise AppError("AI_BUDGET_EXCEEDED", "The monthly AI budget is used up")
