"""CO-02 PriceTable, CG-01 CostGuard at 79 / 80 / 100 % (B6 4-5, NFR13)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ai_service.composition import create_price_table
from ai_service.core.cost import (
    CostEntry,
    CostGuard,
    CostRecorder,
    CostRef,
    Feature,
    PriceTable,
    TokenPrice,
)
from ai_service.core.errors import AppError
from ai_service.core.settings_provider import StaticSettings
from tests.conftest import build_settings

NOW = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
PRICES = PriceTable(
    {"openai:m": TokenPrice(Decimal("0.10"), Decimal("0.50"))},
    {"tryon:x": Decimal("0.075")},
)


class MemoryStore:
    def __init__(self, spent: str = "0", broken: bool = False) -> None:
        self.entries: list[CostEntry] = []
        self.since: list[datetime] = []
        self._spent = Decimal(spent)
        self._broken = broken

    async def add(self, entry: CostEntry) -> None:
        if self._broken:
            raise RuntimeError("database down")
        self.entries.append(entry)

    async def sum_since(self, start: datetime) -> Decimal:
        self.since.append(start)
        return self._spent


def test_co02_token_and_unit_prices() -> None:
    assert PRICES.token_cost("openai:m", 1_000_000, 200_000) == Decimal("0.2000")
    assert PRICES.cost("tryon:x", Feature.TRYON_IMAGE, 2) == Decimal("0.1500")


def test_co02_an_unknown_price_is_empty_not_zero() -> None:
    assert PRICES.token_cost("openai:other", 1000, 10) is None
    assert PRICES.cost("tryon:y", Feature.TRYON_IMAGE, 1) is None
    assert PRICES.cost("openai:other", Feature.EMBEDDING, 10) is None


async def test_recorder_sums_tokens_and_keeps_the_link() -> None:
    store = MemoryStore()
    ref = CostRef(conversation_id=None, tryon_job_id=None)
    await CostRecorder(store, PRICES).record_tokens(Feature.CHAT, "openai:m", 900, 100, ref)
    [entry] = store.entries
    assert (entry.units, entry.cost_usd) == (1000, Decimal("0.0001"))


async def test_recording_failure_never_reaches_the_caller(caplog) -> None:
    recorder = CostRecorder(MemoryStore(broken=True), PRICES)
    await recorder.record_units(Feature.EMBEDDING, "openai:m", 5)
    assert "Could not record the cost" in caplog.text


@pytest.mark.parametrize(
    ("spent", "warning", "exhausted"),
    [("79.99", False, False), ("80", True, False), ("99.99", True, False), ("100", True, True)],
)
async def test_cg01_status_thresholds(spent: str, warning: bool, exhausted: bool) -> None:
    status = await CostGuard(MemoryStore(spent), StaticSettings()).status(NOW)
    assert (status.warning, status.exhausted, status.budget) == (warning, exhausted, Decimal(100))


async def test_cg01_the_month_starts_at_vietnam_midnight() -> None:
    store = MemoryStore()
    # 1 December 02:00 in Vietnam is still 30 November in UTC.
    await CostGuard(store, StaticSettings()).status(datetime(2026, 11, 30, 19, 0, tzinfo=UTC))
    assert store.since[0].isoformat() == "2026-12-01T00:00:00+07:00"


@pytest.mark.parametrize(
    "feature",
    [Feature.TRYON_IMAGE, Feature.TRYON_VIDEO, Feature.WEBCAM, Feature.PRODUCT_DRAFT],
)
async def test_cg01_gated_features_stop_at_the_budget(feature: Feature) -> None:
    settings = StaticSettings({"ai.budget_usd_month": 10})
    await CostGuard(MemoryStore("9.99"), settings).ensure_available(feature, NOW)
    with pytest.raises(AppError) as exc:
        await CostGuard(MemoryStore("10"), settings).ensure_available(feature, NOW)
    assert exc.value.code == "AI_BUDGET_EXCEEDED" and exc.value.status == 503


@pytest.mark.parametrize("feature", [Feature.CHAT, Feature.GUARDRAIL, Feature.EMBEDDING])
async def test_cg01_chat_and_indexing_keep_running(feature: Feature) -> None:
    store = MemoryStore("500")
    await CostGuard(store, StaticSettings()).ensure_available(feature, NOW)
    assert store.since == []  # not even queried


def test_co02_a_float_unit_price_is_accepted() -> None:
    table = PriceTable(units={"tryon:x": 0.075})
    assert table.cost("tryon:x", Feature.TRYON_IMAGE, 2) == Decimal("0.1500")


def test_hg03_every_default_model_has_a_price() -> None:
    settings = build_settings()
    table = create_price_table(settings)
    embedding = f"gemini:{settings.embedding_model}"
    chat = (settings.openai_chat_model, settings.openai_guardrail_model)

    for model in (*(f"openai:{name}" for name in chat), embedding):
        assert table.token_cost(model, 1_000_000, 0) is not None, model
    assert table.cost(embedding, Feature.EMBEDDING, 1_000_000) == Decimal("0.15")
