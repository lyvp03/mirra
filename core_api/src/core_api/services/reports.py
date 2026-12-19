"""ReportService (B6 3-4; UC26; plan C9 rule 6, D16-D18): read-only sales aggregates over Vietnam
days, with ai_service's usage asked for at the same time. ai_service gets 3 seconds; without its
answer `ai` and `tryon_conversion` are null and the sales part is still shown (UC26 2a).

Reading orders from Administration is the accepted exception of B6 7-2 (a report reads across).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from pydantic import ValidationError

from core_api.adapters.ai_usage import AI_TIMEOUT_SECONDS, AiUsageClient
from core_api.core.errors import AppError, FieldError
from core_api.core.uow import UnitOfWork
from core_api.domain.orders import OrderStatus
from core_api.domain.reports import (
    TOP_PRODUCTS,
    CsvSection,
    InvalidPeriod,
    Purchase,
    ReportPeriod,
    TryOnPair,
    average_order_value,
    build_csv,
    tryon_conversion,
)
from core_api.repositories.orders import OrderRepository
from core_api.schemas.reports import (
    AiSummary,
    AiUsageIn,
    DayRevenue,
    ReportSummary,
    TopProduct,
    TryOnConversion,
)

logger = logging.getLogger(__name__)


class ReportService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        ai: AiUsageClient,
        ai_timeout: float = AI_TIMEOUT_SECONDS,
    ) -> None:
        self._uow_factory = uow_factory
        self._ai = ai
        self._ai_timeout = ai_timeout

    async def summary(self, start: date, end: date) -> ReportSummary:
        period = _period(start, end)
        asked = asyncio.create_task(self._ai_usage(period))
        try:
            async with self._uow_factory() as uow:
                orders = OrderRepository(uow.session)
                first, after = period.first_instant, period.after_instant
                by_status = await orders.revenue_by_status(first, after)
                by_day = {d: (r, n) for d, r, n in await orders.revenue_by_day(first, after)}
                top = await orders.top_products(first, after, TOP_PRODUCTS)
        except BaseException:
            asked.cancel()
            raise
        usage = await asked
        delivered = [(n, total) for s, n, total in by_status if s == OrderStatus.DELIVERED]
        delivered_count, revenue = delivered[0] if delivered else (0, 0)
        return ReportSummary(
            from_=period.start,
            to=period.end,
            revenue=revenue,
            order_count=sum(n for _, n, _ in by_status),
            delivered_count=delivered_count,
            aov=average_order_value(revenue, delivered_count),
            orders_by_status={status: n for status, n, _ in by_status},
            revenue_by_day=[
                DayRevenue(
                    date=day, revenue=by_day.get(day, (0, 0))[0], orders=by_day.get(day, (0, 0))[1]
                )
                for day in period.days()
            ],
            top_products=[
                TopProduct(product_id=pid, slug=slug, product_name=name, quantity=q, revenue=r)
                for pid, slug, name, q, r in top
            ],
            ai=None if usage is None else AiSummary(**usage.model_dump(exclude={"tryon_pairs"})),
            tryon_conversion=await self._conversion(period, usage),
        )

    async def export_csv(self, start: date, end: date) -> bytes:
        """The same summary as four sections (D18)."""
        report = await self.summary(start, end)
        overview: list[list[Any]] = [
            ["Từ ngày", report.from_.isoformat()],
            ["Đến ngày", report.to.isoformat()],
            ["Doanh thu (VND)", report.revenue],
            ["Số đơn", report.order_count],
            ["Đơn đã giao", report.delivered_count],
            ["Giá trị đơn trung bình (VND)", report.aov],
        ]
        if report.ai is not None:
            cost = round(sum(c.cost_usd for c in report.ai.costs), 4)
            overview.append(["Chi phí AI (USD)", cost])
        if report.tryon_conversion is not None:
            conversion = report.tryon_conversion
            overview.append(["Khách đã thử đồ", conversion.tried])
            overview.append(["Thử đồ rồi mua", conversion.bought])
            overview.append(["Tỉ lệ thử đồ rồi mua", conversion.rate])
        return build_csv(
            [
                CsvSection("Tổng quan", ["Chỉ số", "Giá trị"], overview),
                CsvSection(
                    "Đơn theo trạng thái",
                    ["Trạng thái", "Số đơn"],
                    [[s, n] for s, n in report.orders_by_status.items()],
                ),
                CsvSection(
                    "Doanh thu theo ngày",
                    ["Ngày", "Doanh thu (VND)", "Số đơn"],
                    [[d.date.isoformat(), d.revenue, d.orders] for d in report.revenue_by_day],
                ),
                CsvSection(
                    "Sản phẩm bán chạy",
                    ["Sản phẩm", "Slug", "Số lượng", "Doanh thu (VND)"],
                    [[p.product_name, p.slug, p.quantity, p.revenue] for p in report.top_products],
                ),
            ]
        )

    async def _ai_usage(self, period: ReportPeriod) -> AiUsageIn | None:
        try:
            async with asyncio.timeout(self._ai_timeout):
                raw = await self._ai.usage_summary(period.start, period.end)
        except TimeoutError:
            logger.warning("ai_service usage summary took longer than %ss", self._ai_timeout)
            return None
        if raw is None:
            return None
        try:
            return AiUsageIn.model_validate(raw)
        except ValidationError as exc:
            logger.warning("ai_service usage summary unreadable: %s", exc.errors()[0]["msg"])
            return None

    async def _conversion(
        self, period: ReportPeriod, usage: AiUsageIn | None
    ) -> TryOnConversion | None:
        if usage is None or usage.tryon_pairs is None:
            return None
        pairs = [TryOnPair(p.user_id, tuple(p.variant_ids), p.first_at) for p in usage.tryon_pairs]
        users = sorted({p.user_id for p in pairs})
        variants = sorted({v for p in pairs for v in p.variant_ids})
        async with self._uow_factory() as uow:
            rows = await OrderRepository(uow.session).bought_after(
                users, variants, period.after_instant
            )
        result = tryon_conversion(pairs, [Purchase(*row) for row in rows])
        return TryOnConversion(tried=result.tried, bought=result.bought, rate=result.rate)


def _period(start: date, end: date) -> ReportPeriod:
    try:
        return ReportPeriod(start, end)
    except InvalidPeriod as exc:
        raise AppError("VALIDATION_ERROR", errors=[FieldError("from", str(exc))]) from exc
