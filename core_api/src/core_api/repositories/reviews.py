"""ReviewRepository (B6 3-2; UC11). It never commits.

`eligible_item` reads `orders` and `order_items` without going through Ordering (B6 7-2: the
review check is a read-only query, so Catalog does not depend on OrderService).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Select, func, select

from core_api.core.repository import Page, Repository
from core_api.domain.reviews import ReviewTarget
from core_api.models.catalog import Product, ProductVariant
from core_api.models.identity import User
from core_api.models.orders import Order, OrderItem
from core_api.models.reviews import Review


@dataclass(frozen=True)
class ReviewRow:
    """A review with what the lists show about it."""

    review: Review
    order_code: str
    color: str  # the line's, as bought
    size: str
    product_id: UUID
    product_name: str
    author: User


class ReviewRepository(Repository[Review]):
    model = Review

    async def eligible_item(
        self, order_code: str, variant_id: UUID, user_id: UUID
    ) -> ReviewTarget | None:
        """None when no order of this user has the code (someone else's is unknown, D12)."""
        order = await self._session.scalar(
            select(Order).where(Order.code == order_code, Order.user_id == user_id)
        )
        if order is None:
            return None
        line = await self._session.scalar(
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.order_id == order.id, OrderItem.variant_id == variant_id)
        )
        reviewed = await self._session.get(Review, (order.id, variant_id))
        return ReviewTarget(order.id, order.status, bool(line), reviewed is not None)

    async def get_locked(self, order_id: UUID, variant_id: UUID) -> Review | None:
        return await self._session.get(
            Review, (order_id, variant_id), populate_existing=True, with_for_update=True
        )

    async def get_row(self, order_id: UUID, variant_id: UUID) -> ReviewRow | None:
        query = _rows().where(Review.order_id == order_id, Review.variant_id == variant_id)
        found = (await self._session.execute(query)).first()
        return None if found is None else _row(found)

    async def list_public(self, product_id: UUID, page: int, size: int) -> Page[ReviewRow]:
        """The visible reviews of a product, newest first."""
        query = _rows().where(Product.id == product_id, Review.hidden.is_(False))
        return await self._rows_page(query, page, size)

    async def admin_list(
        self,
        product_id: UUID | None,
        hidden: bool | None,
        rating: int | None,
        page: int,
        size: int,
    ) -> Page[ReviewRow]:
        query = _rows()
        if product_id is not None:
            query = query.where(Product.id == product_id)
        if hidden is not None:
            query = query.where(Review.hidden.is_(hidden))
        if rating is not None:
            query = query.where(Review.rating == rating)
        return await self._rows_page(query, page, size)

    async def ratings(self, product_ids: Sequence[UUID]) -> dict[UUID, tuple[int, int]]:
        """product id -> (sum, count) of its visible ratings; products without any are absent."""
        if not product_ids:
            return {}
        query = (
            select(ProductVariant.product_id, func.sum(Review.rating), func.count())
            .join(ProductVariant, ProductVariant.id == Review.variant_id)
            .where(ProductVariant.product_id.in_(product_ids), Review.hidden.is_(False))
            .group_by(ProductVariant.product_id)
        )
        rows = await self._session.execute(query)
        return {product: (int(total), int(count)) for product, total, count in rows}

    async def sold(self, product_ids: Sequence[UUID]) -> dict[UUID, int]:
        """product id -> units on delivered orders; products with none are absent."""
        if not product_ids:
            return {}
        query = (
            select(ProductVariant.product_id, func.sum(OrderItem.quantity))
            .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(ProductVariant.product_id.in_(product_ids), Order.status == "DELIVERED")
            .group_by(ProductVariant.product_id)
        )
        rows = await self._session.execute(query)
        return {product: int(units) for product, units in rows}

    async def for_order(self, order_id: UUID) -> dict[UUID, Review]:
        """variant id -> review of this order's lines, hidden ones too (the author sees them)."""
        found = await self._session.scalars(select(Review).where(Review.order_id == order_id))
        return {review.variant_id: review for review in found}

    async def _rows_page(self, query: Select, page: int, size: int) -> Page[ReviewRow]:
        if page < 1 or not 1 <= size <= 100:
            raise ValueError(f"page {page} and size {size} must be checked by the route")
        total = await self._session.scalar(
            select(func.count()).select_from(query.order_by(None).subquery())
        )
        ordered = query.order_by(Review.created_at.desc(), Review.order_id, Review.variant_id)
        rows = await self._session.execute(ordered.offset((page - 1) * size).limit(size))
        return Page([_row(found) for found in rows], page, size, int(total or 0))


def _rows() -> Select:
    return (
        select(Review, Order.code, OrderItem.color, OrderItem.size, Product.id, Product.name, User)
        .join(
            OrderItem,
            (OrderItem.order_id == Review.order_id) & (OrderItem.variant_id == Review.variant_id),
        )
        .join(Order, Order.id == Review.order_id)
        .join(User, User.id == Order.user_id)
        .join(ProductVariant, ProductVariant.id == Review.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
    )


def _row(found) -> ReviewRow:
    review, code, color, size, product_id, product_name, author = found
    return ReviewRow(review, code, color, size, product_id, product_name, author)
