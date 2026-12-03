"""CartService (B6 3-3; UC06): the server cart of a signed-in Customer.

Every method is one unit of work and answers the whole cart. Prices come from PricingService inside
that unit of work, and a product that is hidden or unpriced is shown but not priced (plan C2
section 9; ADR 0021). The cart reserves nothing (BR06): stock only refuses a line being raised.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from core_api.core.errors import AppError, FieldError
from core_api.core.jobs import IdempotencyStore
from core_api.core.security import CurrentUser
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.cart import MAX_QUANTITY, CartLine, CartRules
from core_api.domain.catalog import (
    PRODUCTS_BUCKET,
    ProductStatus,
    colour_order,
    ordered_images,
    size_order,
)
from core_api.models.catalog import Product, ProductVariant
from core_api.repositories.cart import CartItemRepository
from core_api.repositories.catalog import VariantRepository
from core_api.repositories.identity import UserRepository
from core_api.schemas.cart import CartLineOut, CartOut, MergeOut, SkippedLine
from core_api.services.pricing import PricingService

IDEMPOTENCY_TTL = 24 * 60 * 60  # B5 1-5: the same key within 24 hours answers the first result


class CartService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        pricing: PricingService,
        storage: ObjectStorage,
        idempotency: IdempotencyStore,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._pricing = pricing
        self._storage = storage
        self._idempotency = idempotency
        self._clock = clock
        self._rules = CartRules()

    async def get(self, user: CurrentUser) -> CartOut:
        async with self._uow_factory() as uow:
            return await self._view(uow, user.id)

    async def set_item(self, user: CurrentUser, variant_id: UUID, quantity: int) -> CartOut:
        """Sets the line (B7 4-6). Raising it beyond the stock is refused; lowering never is
        (plan C4 rule 4). A hidden product cannot be changed, only removed."""
        if not self._rules.is_valid_quantity(quantity):
            raise AppError(
                "VALIDATION_ERROR",
                errors=[FieldError("quantity", f"must be between 1 and {MAX_QUANTITY}")],
            )
        async with self._uow_factory() as uow:
            found = await VariantRepository(uow.session).get_many([variant_id])
            if not found:
                raise AppError("NOT_FOUND", "No such variant")
            [(variant, product)] = found
            if not purchasable(product):
                raise AppError("PRODUCT_UNAVAILABLE", f"{product.name} is not sold any more")
            lines = CartItemRepository(uow.session)
            old = await lines.quantity_of(user.id, variant_id)
            if self._rules.beyond_stock(old, quantity, variant.stock):
                raise AppError("OUT_OF_STOCK", f"{product.name} has {variant.stock} left")
            await lines.upsert(user.id, variant_id, quantity)
            out = await self._view(uow, user.id)
            await uow.commit()
        return out

    async def remove_item(self, user: CurrentUser, variant_id: UUID) -> CartOut:
        """Also when there is no such line."""
        async with self._uow_factory() as uow:
            await CartItemRepository(uow.session).delete_line(user.id, variant_id)
            out = await self._view(uow, user.id)
            await uow.commit()
        return out

    async def merge(
        self, user: CurrentUser, lines: Sequence[CartLine], idem_key: str | None = None
    ) -> MergeOut:
        """Adds the browser cart (UC06.3): duplicates and existing lines summed and capped;
        unknown and hidden variants skipped; sold-out lines kept, their warning in the answer.
        With a key, the first result is answered again for 24 hours (plan C4 rule 5)."""
        scope = f"cart-merge:{user.id}"
        if idem_key is not None and (stored := await self._idempotency.get(idem_key, scope)):
            return MergeOut.model_validate(stored)
        async with self._uow_factory() as uow:
            # One merge of this customer at a time, so a repeated key waits for the first.
            if await UserRepository(uow.session).lock(user.id) is None:
                raise AppError("UNAUTHENTICATED", "The account no longer exists")
            if idem_key is not None and (stored := await self._idempotency.get(idem_key, scope)):
                return MergeOut.model_validate(stored)
            wanted = list(dict.fromkeys(line.variant_id for line in lines))
            found = await VariantRepository(uow.session).get_many(wanted)
            products = {variant.id: product for variant, product in found}
            skipped = [
                SkippedLine(
                    variant_id=v,
                    reason="NOT_FOUND" if v not in products else "PRODUCT_UNAVAILABLE",
                )
                for v in wanted
                if v not in products or not purchasable(products[v])
            ]
            kept = [line for line in lines if line.variant_id in products]
            kept = [line for line in kept if purchasable(products[line.variant_id])]
            repo = CartItemRepository(uow.session)
            for variant_id, quantity in self._rules.merged({}, kept).items():
                await repo.add_or_increase(user.id, variant_id, quantity)
            cart = await self._view(uow, user.id)
            out = MergeOut(**cart.model_dump(), skipped=skipped)
            if idem_key is None:
                await uow.commit()
                return out
            # Saved while the lock is held, so a repeat waiting for it finds the answer; dropped
            # again when the commit fails, so a retry merges then.
            await self._idempotency.save(
                idem_key, scope, out.model_dump(mode="json"), IDEMPOTENCY_TTL
            )
            try:
                await uow.commit()
            except BaseException:
                await self._idempotency.forget(idem_key, scope)
                raise
        return out

    async def _view(self, uow: UnitOfWork, user_id: UUID) -> CartOut:
        rows = await CartItemRepository(uow.session).lines(user_id)
        # B4 cart_items has no time column: lines are kept in catalog order.
        rows.sort(key=lambda r: (r[2].name, r[2].id, r[1].color, size_order(r[1].size), r[1].id))
        priced = {p.id: p.price for _, _, p in rows if purchasable(p) and p.price is not None}
        prices = await self._pricing.of_products(uow, priced, self._clock())
        items = [
            self._line(item.quantity, variant, product, prices.get(product.id))
            for item, variant, product in rows
        ]
        subtotal = sum(i.unit_price * i.quantity for i in items if i.unit_price is not None)
        return CartOut(items=items, subtotal=subtotal)

    def _line(
        self, quantity: int, variant: ProductVariant, product: Product, price: int | None
    ) -> CartLineOut:
        return line_out(self._storage, quantity, variant, product, price)


def line_out(
    storage: ObjectStorage,
    quantity: int,
    variant: ProductVariant,
    product: Product,
    price: int | None,
) -> CartLineOut:
    """A cart or quote line (ADR 0021; the quote reuses the shape, plan C5 section 2)."""
    sellable = purchasable(product)
    return CartLineOut(
        variant_id=variant.id,
        product_id=product.id,
        product_slug=product.slug,
        product_name=product.name,
        color=variant.color,
        size=variant.size,
        quantity=quantity,
        unit_price=price if sellable else None,
        original_price=product.price,
        in_stock=variant.stock >= quantity,
        available=variant.stock if variant.stock < quantity else None,
        purchasable=sellable,
        thumbnail_url=variant_thumbnail(storage, variant, product),
    )


def variant_thumbnail(
    storage: ObjectStorage, variant: ProductVariant, product: Product
) -> str | None:
    """The first photo of the colour in the product's order, else the product's first."""
    images = ordered_images(product.images, colour_order(product.variants))
    own = [i for i in images if i.color == variant.color]
    chosen = (own or images or [None])[0]
    if chosen is None:
        return None
    return storage.public_url(PRODUCTS_BUCKET, chosen.object_key)


def purchasable(product: Product) -> bool:
    return product.status == ProductStatus.PUBLISHED and product.price is not None
