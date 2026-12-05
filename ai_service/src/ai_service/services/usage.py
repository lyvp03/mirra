"""UsageService (B6 4-5): the numbers core's ReportService shows (UC26, NFR13).

It reads the try-on, webcam and conversation tables only to count them (B6 4-5: a reporting
exception to component boundaries).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from ai_service.core.cost import CostGuard
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.observability import day_range
from ai_service.domain.tryon import JobStatus
from ai_service.repositories.ai_cost_record import AICostRecordRepository
from ai_service.repositories.conversation import ConversationRepository
from ai_service.repositories.tryon import TryOnJobRepository
from ai_service.repositories.webcam import WebcamSessionRepository
from ai_service.schemas.observability import (
    AiUsage,
    BudgetOut,
    DayCostOut,
    FeatureCostOut,
    JobKindUsage,
    RoleCount,
    TryOnPair,
)

MAX_DAYS = 366
MAX_TRYON_PAIRS = 5000  # plan c9 D17: enough for a year of a small shop, bounded for core


class UsageService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        guard: CostGuard,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._guard = guard
        self._clock = clock

    async def summary(self, start: date, end: date) -> AiUsage:
        if not timedelta(0) <= end - start < timedelta(days=MAX_DAYS):
            raise AppError("VALIDATION_ERROR", f"Khoảng thời gian phải từ 1 đến {MAX_DAYS} ngày.")
        first, after = day_range(start, end)
        assert first is not None and after is not None
        async with self._uow_factory() as uow:
            tryon = TryOnJobRepository(uow.session)
            jobs = await tryon.count_by_kind_status(first, after)
            pairs = await tryon.tried_pairs(first, after, MAX_TRYON_PAIRS)
            seconds = await WebcamSessionRepository(uow.session).sum_used_between(first, after)
            roles = await ConversationRepository(uow.session).count_by_role(first, after)
            costs = AICostRecordRepository(uow.session)
            by_feature = await costs.sum_by_feature(start, end)
            by_day = await costs.sum_by_day(start, end)
        status = await self._guard.status(self._clock())
        return AiUsage(
            start=start,
            end=end,
            tryon_jobs=_job_usage(jobs),
            webcam_seconds=seconds,
            conversations=[RoleCount(role=role, count=count) for role, count in roles],
            costs=[
                FeatureCostOut(feature=c.feature, units=c.units, cost_usd=float(c.cost_usd))
                for c in by_feature
            ],
            by_day=[DayCostOut(date=d.day, cost_usd=float(d.cost_usd)) for d in by_day],
            budget=BudgetOut(
                spent_usd=float(status.spent),
                cap_usd=float(status.budget),
                ratio=round(float(status.ratio), 4),
                warning=status.warning,
            ),
            tryon_pairs=_tryon_pairs(pairs),
        )


def _tryon_pairs(pairs: list[tuple[UUID, UUID, datetime]]) -> list[TryOnPair]:
    """One entry per customer: the variants tried (first tried first) and the first completion."""
    by_user: dict[UUID, TryOnPair] = {}
    for user_id, variant_id, at in pairs:  # earliest first
        entry = by_user.get(user_id)
        if entry is None:
            by_user[user_id] = TryOnPair(user_id=user_id, variant_ids=[variant_id], first_at=at)
        else:
            entry.variant_ids.append(variant_id)
    return list(by_user.values())


def _job_usage(counts: list[tuple[str, str, int]]) -> list[JobKindUsage]:
    by_kind: dict[str, dict[str, int]] = {}
    for kind, status, count in counts:
        by_kind.setdefault(kind, {})[status] = count
    usage = []
    for kind, statuses in sorted(by_kind.items()):
        completed = statuses.get(JobStatus.COMPLETED, 0)
        failed = statuses.get(JobStatus.FAILED, 0)
        finished = completed + failed
        usage.append(
            JobKindUsage(
                kind=kind,
                total=sum(statuses.values()),
                completed=completed,
                failed=failed,
                success_rate=round(completed / finished, 4) if finished else None,
            )
        )
    return usage
