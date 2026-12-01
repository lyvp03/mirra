"""CatalogService (B6 3-2; UC05): what visitors see. Only published products exist for them
(BR03). Writing the catalog arrives with staff and administration (roadmap C8, C9).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from core_api.core.errors import AppError
from core_api.core.repository import Page
from core_api.core.settings_provider import SettingsProvider
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import (
    PRODUCTS_BUCKET,
    ProductFilter,
    ProductStatus,
    low_stock,
    size_order,
)
from core_api.models.catalog import Product, ProductImage, ProductVariant
from core_api.repositories.catalog import CategoryRepository, ProductRepository
from core_api.schemas.catalog import (
    CardVariant,
    CategoryOut,
    DetailVariant,
    ImageOut,
    ProductCard,
    ProductDetail,
    SizeChartOut,
)
from core_api.services.pricing import PricingService


class CatalogService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        pricing: PricingService,
        storage: ObjectStorage,
        settings: SettingsProvider,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._pricing = pricing
        self._storage = storage
        self._settings = settings
        self._clock = clock

    async def list_categories(self) -> list[CategoryOut]:
        async with self._uow_factory() as uow:
            found = await CategoryRepository(uow.session).in_menu_order()
            return [CategoryOut(slug=c.slug, name=c.name, slot=c.slot) for c in found]

    async def list_products(self, f: ProductFilter, page: int) -> Page[ProductCard]:
        now = self._clock()  # one moment for filtering, sorting and the prices shown
        async with self._uow_factory() as uow:
            found = await ProductRepository(uow.session).search(f, page, now)
            prices = await self._pricing.of_products(
                uow, {p.id: _base(p) for p in found.items}, now
            )
            cards = [self._card(p, prices[p.id]) for p in found.items]
        return Page(cards, found.page, found.page_size, found.total)

    async def get_product(self, slug: str) -> ProductDetail:
        threshold = await self._settings.get("inventory.low_stock_threshold")
        now = self._clock()
        async with self._uow_factory() as uow:
            product = await ProductRepository(uow.session).get_by_slug(slug)
            if product is None or product.status != ProductStatus.PUBLISHED:
                raise AppError("NOT_FOUND", "No such product")
            prices = await self._pricing.of_products(uow, {product.id: _base(product)}, now)
            card = self._card(product, prices[product.id])
            stock = {v.id: v.stock for v in product.variants}
            chart = product.size_chart
            return ProductDetail(
                **card.model_dump(exclude={"variants"}),
                variants=[
                    DetailVariant(**v.model_dump(), low_stock=low_stock(stock[v.id], threshold))
                    for v in card.variants
                ],
                size_chart=SizeChartOut(name=chart.name, measurements=chart.measurements)
                if chart
                else None,
            )

    def _card(self, product: Product, price: int) -> ProductCard:
        base = _base(product)
        # Colours in the order of their first SKU: the first colour's main photo leads.
        colors = list(dict.fromkeys(v.color for v in sorted(product.variants, key=_by_sku)))
        rank = {color: position for position, color in enumerate(colors)}

        def variant_order(v: ProductVariant) -> tuple:
            return rank[v.color], size_order(v.size)

        def image_order(i: ProductImage) -> tuple:  # photos for every colour come last
            return rank.get(i.color, len(rank)), i.position, i.object_key

        return ProductCard(
            id=product.id,
            slug=product.slug,
            name=product.name,
            name_vi=product.name_vi,
            category=product.category.slug,
            description=product.description,
            material=product.material,
            price=base,
            sale_price=price if price < base else None,
            try_on_enabled=product.try_on_enabled,
            rating_avg=None,  # reviews: roadmap C9
            rating_count=0,
            variants=[
                CardVariant(
                    id=v.id,
                    color=v.color,
                    color_hex=v.color_hex,
                    size=v.size,
                    in_stock=v.stock > 0,
                    effective_price=price,
                )
                for v in sorted(product.variants, key=variant_order)
            ],
            images=[
                ImageOut(
                    url=self._storage.public_url(PRODUCTS_BUCKET, i.object_key),
                    color=i.color,
                    kind=i.kind,
                    position=i.position,
                )
                for i in sorted(product.images, key=image_order)
            ],
        )


def _by_sku(variant: ProductVariant) -> str:
    return variant.sku


def _base(product: Product) -> int:
    assert product.price is not None  # published products have one (a table constraint)
    return product.price
