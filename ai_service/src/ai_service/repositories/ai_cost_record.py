"""AICostRecordRepository (B6 4-5) and the CostStore built on it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.core.cost import CostEntry
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import VN_TZ
from ai_service.models.ai_cost_record import AICostRecord


@dataclass(frozen=True)
class FeatureCost:
    feature: str
    units: int
    cost_usd: Decimal


@dataclass(frozen=True)
class DayCost:
    day: date  # Vietnam calendar day
    cost_usd: Decimal


def _between(start: date, end: date):
    """Rows of the Vietnam days start..end, both included."""
    first = datetime.combine(start, time(), tzinfo=VN_TZ)
    after = datetime.combine(end + timedelta(days=1), time(), tzinfo=VN_TZ)
    return (AICostRecord.created_at >= first) & (AICostRecord.created_at < after)


_COST = func.coalesce(func.sum(AICostRecord.cost_usd), 0)


class AICostRecordRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: CostEntry) -> None:
        self._session.add(
            AICostRecord(
                feature=entry.feature,
                provider=entry.provider,
                units=entry.units,
                cost_usd=entry.cost_usd,
                conversation_id=entry.ref.conversation_id,
                tryon_job_id=entry.ref.tryon_job_id,
                webcam_session_id=entry.ref.webcam_session_id,
            )
        )
        await self._session.flush()

    async def sum_by_feature(self, start: date, end: date) -> list[FeatureCost]:
        rows = await self._session.execute(
            select(AICostRecord.feature, func.sum(AICostRecord.units), _COST)
            .where(_between(start, end))
            .group_by(AICostRecord.feature)
            .order_by(AICostRecord.feature)
        )
        return [FeatureCost(feature, int(units), cost) for feature, units, cost in rows]

    async def sum_by_day(self, start: date, end: date) -> list[DayCost]:
        day = func.date(func.timezone("Asia/Ho_Chi_Minh", AICostRecord.created_at)).label("day")
        rows = await self._session.execute(
            select(day, _COST).where(_between(start, end)).group_by(day).order_by(day)
        )
        return [DayCost(when, cost) for when, cost in rows]

    async def totals_by_conversation(self, ids: Sequence[UUID]) -> dict[UUID, Decimal]:
        rows = await self._session.execute(
            select(AICostRecord.conversation_id, _COST)
            .where(AICostRecord.conversation_id.in_(ids))
            .group_by(AICostRecord.conversation_id)
        )
        return {id: cost for id, cost in rows}

    async def sum_for_conversation(self, id: UUID) -> list[FeatureCost]:
        rows = await self._session.execute(
            select(AICostRecord.feature, func.sum(AICostRecord.units), _COST)
            .where(AICostRecord.conversation_id == id)
            .group_by(AICostRecord.feature)
            .order_by(AICostRecord.feature)
        )
        return [FeatureCost(feature, int(units), cost) for feature, units, cost in rows]

    async def sum_since(self, start: datetime) -> Decimal:
        total = await self._session.scalar(select(_COST).where(AICostRecord.created_at >= start))
        return Decimal(total or 0)


class SqlCostStore:
    """core.cost.CostStore: every call is its own unit of work."""

    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    async def add(self, entry: CostEntry) -> None:
        async with self._uow_factory() as uow:
            await AICostRecordRepository(uow.session).add(entry)
            await uow.commit()

    async def sum_since(self, start: datetime) -> Decimal:
        async with self._uow_factory() as uow:
            return await AICostRecordRepository(uow.session).sum_since(start)
