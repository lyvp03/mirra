"""PricingService (B6 3-2): what products cost at a moment, always through PriceCalculator.
Setting prices and promotions arrives with administration (roadmap C9).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from uuid import UUID

from core_api.core.uow import UnitOfWork
from core_api.domain.pricing import PriceCalculator
from core_api.repositories.catalog import PromotionRepository, VariantRepository


class PricingService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], calculator: PriceCalculator | None = None
    ) -> None:
        self._uow_factory = uow_factory
        self._calculator = calculator or PriceCalculator()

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
