"""OrderRepository, PaymentRepository and LedgerRepository (B6 3-3). They never commit.

`search` (C7) and `find_expired_unpaid` (C6) arrive with their milestones.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import selectinload

from core_api.core.repository import Page, Repository
from core_api.domain.inventory import LedgerDraft
from core_api.domain.orders import FINAL_STATUSES, OrderStatus, PaymentMethod, PaymentStatus
from core_api.models.catalog import Product, ProductVariant
from core_api.models.orders import (
    InventoryLedger,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    order_code_seq,
)


class OrderRepository(Repository[Order]):
    model = Order

    async def get_by_code(self, code: str, *, for_update: bool = False) -> Order | None:
        """With `for_update` the row is locked: two cancels of one order run one after the
        other."""
        query = select(Order).where(Order.code == code)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self._session.scalar(query)

    async def list_by_user(
        self, user_id: UUID, status: str | None, page: int, size: int
    ) -> Page[Order]:
        """Newest first (UC09; B4 8-1 index)."""
        query = select(Order).where(Order.user_id == user_id)
        if status is not None:
            query = query.where(Order.status == status)
        return await self.page(query.order_by(Order.created_at.desc(), Order.id), page, size)

    async def get_locked(self, order_id: UUID) -> Order | None:
        """Re-read by id and lock the row (the expiry job, plan C6 rule 8)."""
        return await self._session.get(
            Order, order_id, populate_existing=True, with_for_update=True
        )

    async def find_expired_unpaid(self, before: datetime, limit: int = 100) -> list[UUID]:
        """VietQR orders still AWAITING_PAYMENT and UNPAID, created before `before`, oldest
        first; ids only, each is re-read `FOR UPDATE` in its own transaction (UC29)."""
        query = (
            select(Order.id)
            .join(
                Payment,
                and_(
                    Payment.order_id == Order.id,
                    Payment.method == PaymentMethod.VIETQR,
                    Payment.status == PaymentStatus.UNPAID,
                ),
            )
            .where(Order.status == OrderStatus.AWAITING_PAYMENT, Order.created_at < before)
            .order_by(Order.created_at, Order.id)
            .limit(limit)
        )
        return list(await self._session.scalars(query))

    async def next_sequence(self) -> int:
        """`nextval('core.order_code_seq')`; never rolls back, so a lost attempt costs a number
        (plan C5 rule 7)."""
        return int(await self._session.scalar(select(order_code_seq.next_value())))

    async def add_items(self, items: Sequence[OrderItem]) -> None:
        self._session.add_all(items)
        await self._session.flush()

    async def items_of(
        self, order_ids: Sequence[UUID]
    ) -> list[tuple[OrderItem, ProductVariant, Product]]:
        """The lines of these orders with the variant and product they point at (for the slug and
        the photo; names and prices are the line's own snapshot), in a stable order."""
        query = (
            select(OrderItem, ProductVariant, Product)
            .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.order_id, OrderItem.product_name, ProductVariant.id)
            .options(selectinload(Product.images), selectinload(Product.variants))
        )
        rows = await self._session.execute(query)
        return [(row[0], row[1], row[2]) for row in rows]

    async def add_history(
        self, order_id: UUID, status: str, actor_id: UUID | None, note: str | None
    ) -> OrderStatusHistory:
        row = OrderStatusHistory(order_id=order_id, status=status, actor_id=actor_id, note=note)
        self._session.add(row)
        await self._session.flush()
        await self._session.refresh(row)
        return row

    async def history_of(self, order_id: UUID) -> list[OrderStatusHistory]:
        query = (
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order_id)
            .order_by(OrderStatusHistory.created_at, OrderStatusHistory.id)
        )
        return list(await self._session.scalars(query))

    async def closed_at(self, order_id: UUID) -> datetime | None:
        """When the latest history row put the order in a final status (B6 3-3, BR12); None
        while the order is open."""
        latest = (
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == order_id)
            .order_by(OrderStatusHistory.created_at.desc(), OrderStatusHistory.id.desc())
            .limit(1)
        )
        row = await self._session.scalar(latest)
        if row is None or row.status not in FINAL_STATUSES:
            return None
        return row.created_at


class PaymentRepository(Repository[Payment]):
    model = Payment

    async def get_by_order(self, order_id: UUID, *, for_update: bool = False) -> Payment | None:
        query = select(Payment).where(Payment.order_id == order_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self._session.scalar(query)

    async def get_by_txn(self, txn_id: str) -> Payment | None:
        return await self._session.scalar(select(Payment).where(Payment.txn_id == txn_id))

    async def by_orders(self, order_ids: Sequence[UUID]) -> dict[UUID, Payment]:
        found = await self._session.scalars(select(Payment).where(Payment.order_id.in_(order_ids)))
        return {payment.order_id: payment for payment in found}


class LedgerRepository(Repository[InventoryLedger]):
    model = InventoryLedger

    async def add_all(self, drafts: Sequence[LedgerDraft]) -> None:
        self._session.add_all(
            InventoryLedger(
                variant_id=d.variant_id,
                delta=d.delta,
                reason=d.reason,
                order_id=d.order_id,
                actor_id=d.actor_id,
                note=d.note,
            )
            for d in drafts
        )
        await self._session.flush()
