"""OrderRepository, PaymentRepository and LedgerRepository (B6 3-3). They never commit.

`search` (C7) and `find_expired_unpaid` (C6) arrive with their milestones.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, case, func, literal_column, or_, select
from sqlalchemy.orm import selectinload

from core_api.core.repository import Page, Repository
from core_api.domain.inventory import LedgerDraft
from core_api.domain.orders import (
    FINAL_STATUSES,
    NOTE_PHONE_CHECKED,
    OrderFilter,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
)
from core_api.models.catalog import Product, ProductVariant
from core_api.models.identity import User
from core_api.models.orders import (
    InventoryLedger,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    order_code_seq,
)

VIETNAM = timezone(timedelta(hours=7))  # staff filter by Vietnam days (plan C7)
VIETNAM_ZONE = "Asia/Ho_Chi_Minh"  # reports group by Vietnam days (plan C9 D16)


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

    async def search(self, f: OrderFilter, page: int, size: int) -> Page[Order]:
        """UC20.1: every order, newest first, filtered as `OrderFilter` says (days are Vietnam
        days, plan C7)."""
        query = select(Order)
        if f.status is not None:
            query = query.where(Order.status == f.status)
        if f.payment_status is not None or f.payment_method is not None:
            query = query.join(Payment, Payment.order_id == Order.id)
            if f.payment_status is not None:
                query = query.where(Payment.status == f.payment_status)
            if f.payment_method is not None:
                query = query.where(Payment.method == f.payment_method)
        if f.date_from is not None:
            query = query.where(Order.created_at >= datetime.combine(f.date_from, time(), VIETNAM))
        if f.date_to is not None:
            end = datetime.combine(f.date_to, time(), VIETNAM) + timedelta(days=1)
            query = query.where(Order.created_at < end)
        needle = f.q.strip()
        if needle:
            query = query.outerjoin(User, User.id == Order.user_id).where(
                or_(
                    Order.code.like(f"{_escaped(needle)}%", escape="\\"),
                    Order.receiver_phone.like(f"{_escaped(needle)}%", escape="\\"),
                    func.lower(func.coalesce(Order.guest_email, User.email)) == needle.lower(),
                )
            )
        return await self.page(query.order_by(Order.created_at.desc(), Order.id), page, size)

    async def phone_checked(self, order_ids: Sequence[UUID]) -> set[UUID]:
        """The orders whose confirmation recorded the BR13 phone call (its history note)."""
        rows = await self._session.scalars(
            select(OrderStatusHistory.order_id).where(
                OrderStatusHistory.order_id.in_(order_ids),
                OrderStatusHistory.status == OrderStatus.CONFIRMED,
                OrderStatusHistory.note == NOTE_PHONE_CHECKED,
            )
        )
        return set(rows)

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

    # ------------------------------------------------------------------ administration (C9)

    async def recent_of_user(self, user_id: UUID, limit: int) -> list[tuple[Order, int]]:
        """A customer's latest orders with their totals (A08), newest first."""
        subtotals = _subtotals()
        query = (
            select(Order, subtotals.c.subtotal + Order.shipping_fee)
            .join(subtotals, subtotals.c.order_id == Order.id)
            .where(Order.user_id == user_id)
            .order_by(Order.created_at.desc(), Order.id)
            .limit(limit)
        )
        return [(order, int(total)) for order, total in await self._session.execute(query)]

    async def status_counts_of_user(self, user_id: UUID) -> dict[str, int]:
        query = (
            select(Order.status, func.count())
            .where(Order.user_id == user_id)
            .group_by(Order.status)
        )
        return {status: int(n) for status, n in await self._session.execute(query)}

    # ------------------------------------------------------------------ reports (UC26, D16)

    async def revenue_by_status(
        self, first: datetime, after: datetime
    ) -> list[tuple[str, int, int]]:
        """(status, orders, their lines and shipping) of the orders created in [first, after)."""
        subtotals = _subtotals()
        query = (
            select(
                Order.status,
                func.count(),
                func.coalesce(func.sum(subtotals.c.subtotal + Order.shipping_fee), 0),
            )
            .join(subtotals, subtotals.c.order_id == Order.id)
            .where(Order.created_at >= first, Order.created_at < after)
            .group_by(Order.status)
            .order_by(Order.status)
        )
        rows = await self._session.execute(query)
        return [(status, int(n), int(total)) for status, n, total in rows]

    async def revenue_by_day(self, first: datetime, after: datetime) -> list[tuple[date, int, int]]:
        """(Vietnam day, delivered revenue, orders) for the days that had orders."""
        subtotals = _subtotals()
        day = func.date(func.timezone(literal_column(f"'{VIETNAM_ZONE}'"), Order.created_at)).label(
            "day"
        )
        delivered = case(
            (Order.status == OrderStatus.DELIVERED, subtotals.c.subtotal + Order.shipping_fee),
            else_=0,
        )
        query = (
            select(day, func.sum(delivered), func.count())
            .join(subtotals, subtotals.c.order_id == Order.id)
            .where(Order.created_at >= first, Order.created_at < after)
            .group_by(day)
        )
        rows = await self._session.execute(query)
        return [(d, int(revenue), int(n)) for d, revenue, n in rows]

    async def top_products(
        self, first: datetime, after: datetime, limit: int
    ) -> list[tuple[UUID, str, str, int, int]]:
        """(product id, slug, name, quantity, revenue) of the delivered lines, by quantity, then
        revenue, then name."""
        quantity = func.sum(OrderItem.quantity)
        revenue = func.sum(OrderItem.unit_price * OrderItem.quantity)
        query = (
            select(Product.id, Product.slug, Product.name, quantity, revenue)
            .join(ProductVariant, ProductVariant.product_id == Product.id)
            .join(OrderItem, OrderItem.variant_id == ProductVariant.id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.status == OrderStatus.DELIVERED,
                Order.created_at >= first,
                Order.created_at < after,
            )
            .group_by(Product.id)
            .order_by(quantity.desc(), revenue.desc(), Product.name, Product.id)
            .limit(limit)
        )
        rows = await self._session.execute(query)
        return [(pid, slug, name, int(q), int(r)) for pid, slug, name, q, r in rows]

    async def bought_after(
        self, user_ids: Sequence[UUID], variant_ids: Sequence[UUID], before: datetime
    ) -> list[tuple[UUID, UUID, datetime]]:
        """(customer, variant, ordered at) of the lines these customers ordered of these
        variants before `before`, cancelled orders left out (D17)."""
        if not user_ids or not variant_ids:
            return []
        query = (
            select(Order.user_id, OrderItem.variant_id, Order.created_at)
            .join(OrderItem, OrderItem.order_id == Order.id)
            .where(
                Order.user_id.in_(user_ids),
                OrderItem.variant_id.in_(variant_ids),
                Order.status != OrderStatus.CANCELLED,
                Order.created_at < before,
            )
        )
        rows = await self._session.execute(query)
        return [(user, variant, at) for user, variant, at in rows]


class PaymentRepository(Repository[Payment]):
    model = Payment

    async def get_by_order(self, order_id: UUID, *, for_update: bool = False) -> Payment | None:
        query = select(Payment).where(Payment.order_id == order_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self._session.scalar(query)

    async def get_by_txn(self, txn_id: str) -> Payment | None:
        return await self._session.scalar(select(Payment).where(Payment.txn_id == txn_id))

    async def refunds(self, status: str, page: int, size: int) -> tuple[list[Payment], int]:
        """UC23.2: the payments in `status` (REFUND_REQUIRED, or REFUNDED for the done ones),
        the one paid longest ago first."""
        base = (
            select(Payment)
            .join(Order, Order.id == Payment.order_id)
            .where(Payment.status == status)
        )
        total = await self._session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self._session.scalars(
            base.order_by(Payment.paid_at.asc().nulls_last(), Order.created_at, Order.id)
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(rows), int(total or 0)

    async def get_locked(self, payment_id: UUID) -> Payment | None:
        return await self._session.get(
            Payment, payment_id, populate_existing=True, with_for_update=True
        )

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

    async def list_for(
        self,
        variant_id: UUID | None,
        start: datetime | None,
        end: datetime | None,
        page: int,
        size: int,
    ) -> tuple[list[tuple[InventoryLedger, str, str | None, User | None]], int]:
        """UC19.3: the rows of one variant (of all without one) in a period, newest first, with
        the SKU, and the order code and the actor when there are any."""
        query = (
            select(InventoryLedger, ProductVariant.sku, Order.code, User)
            .join(ProductVariant, ProductVariant.id == InventoryLedger.variant_id)
            .outerjoin(Order, Order.id == InventoryLedger.order_id)
            .outerjoin(User, User.id == InventoryLedger.actor_id)
        )
        if variant_id is not None:
            query = query.where(InventoryLedger.variant_id == variant_id)
        if start is not None:
            query = query.where(InventoryLedger.created_at >= start)
        if end is not None:
            query = query.where(InventoryLedger.created_at < end)
        total = await self._session.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self._session.execute(
            query.order_by(InventoryLedger.created_at.desc(), InventoryLedger.id)
            .offset((page - 1) * size)
            .limit(size)
        )
        return [(row[0], row[1], row[2], row[3]) for row in rows], int(total or 0)


def _subtotals():
    """order id -> the sum of its lines."""
    return (
        select(
            OrderItem.order_id,
            func.sum(OrderItem.unit_price * OrderItem.quantity).label("subtotal"),
        )
        .group_by(OrderItem.order_id)
        .subquery()
    )


def _escaped(needle: str) -> str:
    """LIKE wildcards typed by staff are literal characters."""
    return needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
