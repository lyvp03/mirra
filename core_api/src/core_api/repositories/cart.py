"""CartItemRepository (B6 3-3): the lines of one user's cart. It never commits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from core_api.core.repository import Repository
from core_api.domain.cart import MAX_QUANTITY
from core_api.models.cart import CartItem
from core_api.models.catalog import Product, ProductVariant


class CartItemRepository(Repository[CartItem]):
    model = CartItem

    async def lines(self, user_id: UUID) -> list[tuple[CartItem, ProductVariant, Product]]:
        """Each line with its variant, and its product with variants and photos."""
        query = (
            select(CartItem, ProductVariant, Product)
            .join(ProductVariant, ProductVariant.id == CartItem.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(CartItem.user_id == user_id)
            .options(selectinload(Product.variants), selectinload(Product.images))
        )
        rows = await self._session.execute(query)
        return [(row[0], row[1], row[2]) for row in rows]

    async def quantity_of(self, user_id: UUID, variant_id: UUID) -> int:
        """0 without a line. Locks the line, so a raise is checked against what it replaces."""
        query = (
            select(CartItem.quantity)
            .where(CartItem.user_id == user_id, CartItem.variant_id == variant_id)
            .with_for_update()
        )
        return int(await self._session.scalar(query) or 0)

    async def upsert(self, user_id: UUID, variant_id: UUID, quantity: int) -> None:
        statement = insert(CartItem).values(
            user_id=user_id, variant_id=variant_id, quantity=quantity
        )
        await self._session.execute(
            statement.on_conflict_do_update(
                index_elements=[CartItem.user_id, CartItem.variant_id],
                set_={"quantity": statement.excluded.quantity},
            )
        )

    async def add_or_increase(self, user_id: UUID, variant_id: UUID, quantity: int) -> None:
        """Adds to the line, capped at the maximum (CartRules.increased, in SQL)."""
        statement = insert(CartItem).values(
            user_id=user_id, variant_id=variant_id, quantity=min(quantity, MAX_QUANTITY)
        )
        await self._session.execute(
            statement.on_conflict_do_update(
                index_elements=[CartItem.user_id, CartItem.variant_id],
                set_={
                    "quantity": func.least(
                        CartItem.quantity + statement.excluded.quantity, MAX_QUANTITY
                    )
                },
            )
        )

    async def delete_line(self, user_id: UUID, variant_id: UUID) -> None:
        await self._session.execute(
            delete(CartItem).where(CartItem.user_id == user_id, CartItem.variant_id == variant_id)
        )
