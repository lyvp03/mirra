"""PricingService (B6 3-2; UC22): what products cost at a moment, always through
PriceCalculator, and the Admin's prices and promotions (plan C8 sections 2 to 4).

A new price or promotion counts from the next read: pages, carts, quotes and orders all ask
here; placed orders keep their own snapshot (BR04). Neither sends `product.changed`: the search
index holds no price (D16). Publishing with the price does, as a VISIBILITY change.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from uuid import UUID

from core_api.core.errors import AppError
from core_api.core.jobs import EventPublisher
from core_api.core.security import CurrentUser
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import ProductStatus
from core_api.domain.events import Change
from core_api.domain.pricing import (
    PriceCalculator,
    PromotionOverlap,
    PromotionRefused,
    PromotionRule,
    PromotionState,
    promotion_state,
)
from core_api.models.catalog import Product, Promotion
from core_api.repositories.catalog import ProductRepository, PromotionRepository, VariantRepository
from core_api.schemas.admin_catalog import (
    AdminProduct,
    PromotionCmd,
    PromotionList,
    PromotionOut,
    PromotionPatch,
)
from core_api.services.catalog_admin import (
    AdminProductView,
    announce,
    audit,
    check_publishable,
    invalid,
    lock_product,
)


class PricingService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        calculator: PriceCalculator | None = None,
        *,
        events: EventPublisher | None = None,
        view: AdminProductView | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`events` and `view` are needed by the Admin's writes only."""
        self._uow_factory = uow_factory
        self._calculator = calculator or PriceCalculator()
        self._events = events
        self._view = view
        self._clock = clock
        self._rule = PromotionRule()

    async def effective_prices(self, variant_ids: Sequence[UUID], at: datetime) -> dict[UUID, int]:
        """Variant id -> price. Unknown variants and products without a price are left out."""
        async with self._uow_factory() as uow:
            found = await VariantRepository(uow.session).base_prices(variant_ids)
            prices = await self.of_products(uow, {p: base for _, p, base in found}, at)
        return {variant: prices[product] for variant, product, _ in found}

    async def of_products(
        self, uow: UnitOfWork, base_prices: Mapping[UUID, int], at: datetime
    ) -> dict[UUID, int]:
        """Product id -> effective price, inside the caller's unit of work."""
        active = await PromotionRepository(uow.session).active_for(list(base_prices), at)
        by_product: dict[UUID, list] = {}
        for promotion in active:
            by_product.setdefault(promotion.product_id, []).append(promotion)
        return {
            product: self._calculator.effective_price(base, by_product.get(product, ()), at)
            for product, base in base_prices.items()
        }

    # ------------------------------------------------------------------ prices (UC22.1)

    async def set_price(
        self, product_id: UUID, price: int, publish: bool, actor: CurrentUser
    ) -> AdminProduct:
        """`publish` also shows a hidden product, once `PublishPolicy` agrees (D2, D3); without
        it the status stays as it is."""
        async with self._uow_factory() as uow:
            product = await lock_product(uow, product_id)
            status = product.status
            product.price = price
            if publish and status != ProductStatus.PUBLISHED:
                check_publishable(product)
                product.status = ProductStatus.PUBLISHED
            product.updated_at = self._clock()
            await uow.session.flush()
            fields = ["price"] if product.status == status else ["price", "status"]
            audit(actor, "product.price", product_id, fields)
            if product.status != status:
                announce(uow, self._publisher(), product_id, Change.VISIBILITY)
            await uow.commit()
        return await self._admin_product(product_id)

    # ------------------------------------------------------------------ promotions (UC22.2)

    async def list_promotions(self, product_id: UUID) -> PromotionList:
        now = self._clock()
        async with self._uow_factory() as uow:
            if await ProductRepository(uow.session).get(product_id) is None:
                raise AppError("NOT_FOUND", "No such product")
            found = await PromotionRepository(uow.session).list_for(product_id)
            return PromotionList(items=[_out(p, now) for p in found])

    async def create_promotion(
        self, product_id: UUID, cmd: PromotionCmd, actor: CurrentUser
    ) -> PromotionOut:
        """Below the price, in a window shared with no other promotion of the product (D15).
        The product's lock makes two overlapping inserts wait for each other."""
        async with self._uow_factory() as uow:
            product = await lock_product(uow, product_id)
            others = await PromotionRepository(uow.session).find_overlapping(
                product_id, cmd.starts_at, cmd.ends_at
            )
            self._check(product.price, cmd.sale_price, cmd.starts_at, cmd.ends_at, others)
            promotion = Promotion(
                product_id=product_id,
                sale_price=cmd.sale_price,
                starts_at=cmd.starts_at,
                ends_at=cmd.ends_at,
            )
            await PromotionRepository(uow.session).add(promotion)
            product.updated_at = self._clock()
            audit(actor, "promotion.create", product_id, [str(promotion.id)])
            out = _out(promotion, self._clock())
            await uow.commit()
        return out

    async def update_promotion(
        self, promotion_id: UUID, cmd: PromotionPatch, actor: CurrentUser
    ) -> PromotionOut:
        """The same checks on the result; an ended promotion is read-only (D15)."""
        changes = cmd.model_dump(exclude_unset=True)
        async with self._uow_factory() as uow:
            product, promotion = await self._editable(uow, promotion_id)
            sale = changes.get("sale_price", promotion.sale_price)
            start = changes.get("starts_at", promotion.starts_at)
            end = changes.get("ends_at", promotion.ends_at)
            others = await PromotionRepository(uow.session).find_overlapping(
                product.id, start, end, except_id=promotion_id
            )
            self._check(product.price, sale, start, end, others)
            promotion.sale_price, promotion.starts_at, promotion.ends_at = sale, start, end
            product.updated_at = self._clock()
            await uow.session.flush()
            audit(actor, "promotion.update", product.id, changes)
            out = _out(promotion, self._clock())
            await uow.commit()
        return out

    async def delete_promotion(self, promotion_id: UUID, actor: CurrentUser) -> None:
        async with self._uow_factory() as uow:
            product, promotion = await self._editable(uow, promotion_id)
            await PromotionRepository(uow.session).delete(promotion)
            product.updated_at = self._clock()
            audit(actor, "promotion.delete", product.id, [str(promotion_id)])
            await uow.commit()

    async def _editable(self, uow: UnitOfWork, promotion_id: UUID) -> tuple[Product, Promotion]:
        promotions = PromotionRepository(uow.session)
        found = await promotions.get(promotion_id)
        if found is None:
            raise AppError("NOT_FOUND", "No such promotion")
        product = await lock_product(uow, found.product_id)
        await uow.session.refresh(found)  # as it is now that the product is locked
        if promotion_state(found.starts_at, found.ends_at, self._clock()) == PromotionState.ENDED:
            raise invalid("ends_at", "Khuyến mãi đã kết thúc, không sửa hay xóa được")
        return product, found

    def _check(
        self,
        base: int | None,
        sale: int,
        start: datetime,
        end: datetime,
        others: Sequence[Promotion],
    ) -> None:
        try:
            self._rule.check(base, sale, start, end, others)
        except PromotionRefused as exc:
            raise invalid(exc.field, exc.message) from exc
        except PromotionOverlap as exc:
            raise AppError(
                "PROMOTION_OVERLAP",
                f"Overlaps promotion {exc.promotion_id}",
                extensions={"promotion_id": str(exc.promotion_id)},
            ) from exc

    async def _admin_product(self, product_id: UUID) -> AdminProduct:
        assert self._view is not None, "PricingService needs a view for the Admin's writes"
        async with self._uow_factory() as uow:
            product = await ProductRepository(uow.session).get_for_staff(product_id)
            if product is None:
                raise AppError("NOT_FOUND", "No such product")
            return await self._view.product(uow.session, product, self._clock())

    def _publisher(self) -> EventPublisher:
        assert self._events is not None, "PricingService needs events for the Admin's writes"
        return self._events


def _out(promotion: Promotion, at: datetime) -> PromotionOut:
    return PromotionOut(
        id=promotion.id,
        product_id=promotion.product_id,
        sale_price=promotion.sale_price,
        starts_at=promotion.starts_at,
        ends_at=promotion.ends_at,
        state=promotion_state(promotion.starts_at, promotion.ends_at, at),
    )
