"""InventoryService (B6 3-3; UC19): the stock list with its low-stock flag, manual receipts and
adjustments through `StockPolicy` with their ledger rows (BR10), and the ledger of a variant.

No event follows a stock change: the search index carries no stock (B5 6-2, plan C5 rule 11).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from core_api.core.errors import AppError
from core_api.core.security import CurrentUser
from core_api.core.settings_provider import SettingsProvider
from core_api.core.uow import UnitOfWork
from core_api.domain.inventory import InsufficientStock, LedgerReason, StockPolicy
from core_api.models.catalog import Product, ProductVariant
from core_api.repositories.catalog import VariantRepository
from core_api.repositories.orders import LedgerRepository
from core_api.schemas.admin import (
    AdjustCmd,
    LedgerActor,
    LedgerPage,
    LedgerRow,
    StockFilter,
    StockPage,
    StockRow,
)

VIETNAM = timezone(timedelta(hours=7))


class InventoryService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], settings: SettingsProvider) -> None:
        self._uow_factory = uow_factory
        self._settings = settings
        self._stock = StockPolicy()

    async def list_stock(self, f: StockFilter, page: int, page_size: int) -> StockPage:
        """UC19.1: lowest stock first; `low_stock=true` keeps the SKUs at or below the
        threshold of `inventory.low_stock_threshold` (B1 6-2)."""
        threshold = await self._threshold()
        async with self._uow_factory() as uow:
            rows, total = await VariantRepository(uow.session).stock_rows(
                low_only=f.low_stock,
                threshold=threshold,
                q=f.q,
                category=f.category,
                page=page,
                size=page_size,
            )
            items = [self._row(variant, product, threshold) for variant, product in rows]
        return StockPage(items=items, page=page, page_size=page_size, total=total)

    async def adjust(self, cmd: AdjustCmd, actor: CurrentUser) -> StockRow:
        """UC19.2: the variant row locked, `StockPolicy.adjust`, one ledger row; a result below
        zero is `INVALID_QUANTITY` (B5 7-1)."""
        threshold = await self._threshold()
        async with self._uow_factory() as uow:
            found = await VariantRepository(uow.session).get_locked(cmd.variant_id)
            if found is None:
                raise AppError("NOT_FOUND", "No such variant")
            variant, product = found
            try:
                draft = self._stock.adjust(
                    variant,
                    cmd.delta,
                    reason=LedgerReason(cmd.reason),
                    actor_id=actor.id,
                    note=cmd.note,
                )
            except InsufficientStock as exc:
                raise AppError(
                    "INVALID_QUANTITY",
                    f"Only {exc.available} in stock; the result would be below zero",
                    extensions={"stock": exc.available},
                ) from exc
            await uow.session.flush()
            await LedgerRepository(uow.session).add_all([draft])
            row = self._row(variant, product, threshold)
            await uow.commit()
        return row

    async def ledger(
        self,
        variant_id: UUID | None,
        date_from: date | None,
        date_to: date | None,
        page: int,
        page_size: int,
    ) -> LedgerPage:
        """UC19.3: the changes of one variant, or of all when none is named, in a period
        (Vietnam days, both ends included), newest first."""
        start = None if date_from is None else datetime.combine(date_from, time(), VIETNAM)
        end = (
            None
            if date_to is None
            else datetime.combine(date_to, time(), VIETNAM) + timedelta(days=1)
        )
        async with self._uow_factory() as uow:
            variants = VariantRepository(uow.session)
            if variant_id is not None and await variants.get(variant_id) is None:
                raise AppError("NOT_FOUND", "No such variant")
            rows, total = await LedgerRepository(uow.session).list_for(
                variant_id, start, end, page, page_size
            )
            items = [
                LedgerRow(
                    id=entry.id,
                    created_at=entry.created_at,
                    variant_id=entry.variant_id,
                    sku=sku,
                    delta=entry.delta,
                    reason=entry.reason,
                    order_id=entry.order_id,
                    order_code=order_code,
                    actor=None
                    if actor is None
                    else LedgerActor(id=actor.id, full_name=actor.full_name),
                    note=entry.note,
                )
                for entry, sku, order_code, actor in rows
            ]
        return LedgerPage(items=items, page=page, page_size=page_size, total=total)

    def _row(self, variant: ProductVariant, product: Product, threshold: int) -> StockRow:
        return StockRow(
            variant_id=variant.id,
            sku=variant.sku,
            product_id=product.id,
            product_slug=product.slug,
            product_name=product.name,
            color=variant.color,
            size=variant.size,
            stock=variant.stock,
            low_stock=self._stock.is_low(variant.stock, threshold),
            product_status=product.status,
        )

    async def _threshold(self) -> int:
        return int(await self._settings.get("inventory.low_stock_threshold"))
