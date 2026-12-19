"""CatalogService (B6 3-2; UC05, UC17, UC18): what visitors see, and what staff manage. Only
published products exist for visitors (BR03). The Staff methods live in `catalog_admin`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from core_api.core.errors import AppError
from core_api.core.jobs import EventPublisher
from core_api.core.repository import Page
from core_api.core.settings_provider import SettingsProvider
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import (
    PRODUCTS_BUCKET,
    FileValidator,
    ProductFilter,
    ProductStatus,
    Slot,
    TryOnPolicy,
    colour_order,
    low_stock,
    shop_images,
    size_order,
)
from core_api.domain.reviews import rating_average
from core_api.models.catalog import Product, ProductVariant
from core_api.repositories.catalog import (
    CategoryRepository,
    ProductRepository,
    VariantRepository,
)
from core_api.repositories.faqs import FaqRepository
from core_api.repositories.reviews import ReviewRepository
from core_api.schemas.catalog import (
    CardVariant,
    CategoryOut,
    DetailVariant,
    ImageOut,
    ProductCard,
    ProductDetail,
    SizeChartOut,
)
from core_api.schemas.internal import (
    FaqDocument,
    IndexDocument,
    ProductDocument,
    SourceType,
    VariantInfo,
)
from core_api.services.catalog_admin import AdminProductView, ProductAdmin
from core_api.services.pricing import PricingService


class CatalogService(ProductAdmin):
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        pricing: PricingService,
        storage: ObjectStorage,
        settings: SettingsProvider,
        events: EventPublisher,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        bucket: str = PRODUCTS_BUCKET,
    ) -> None:
        self._uow_factory = uow_factory
        self._pricing = pricing
        self._storage = storage
        self._settings = settings
        self._events = events
        self._clock = clock
        self._bucket = bucket
        self._view = AdminProductView(storage, bucket)
        self._files = FileValidator()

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
            ids = [p.id for p in found.items]
            reviews = ReviewRepository(uow.session)
            ratings = await reviews.ratings(ids)
            sold = await reviews.sold(ids)
            cards = [
                self._card(p, prices[p.id], ratings.get(p.id), sold.get(p.id, 0))
                for p in found.items
            ]
        return Page(cards, found.page, found.page_size, found.total)

    async def get_product(self, slug: str) -> ProductDetail:
        threshold = await self._settings.get("inventory.low_stock_threshold")
        now = self._clock()
        async with self._uow_factory() as uow:
            product = await ProductRepository(uow.session).get_by_slug(slug)
            if product is None or product.status != ProductStatus.PUBLISHED:
                raise AppError("NOT_FOUND", "No such product")
            prices = await self._pricing.of_products(uow, {product.id: _base(product)}, now)
            reviews = ReviewRepository(uow.session)
            ratings = await reviews.ratings([product.id])
            sold = await reviews.sold([product.id])
            card = self._card(
                product, prices[product.id], ratings.get(product.id), sold.get(product.id, 0)
            )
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

    def _card(
        self, product: Product, price: int, rating: tuple[int, int] | None, sold: int = 0
    ) -> ProductCard:
        """`rating`: (sum, count) of the visible reviews (D15)."""
        base = _base(product)
        total, count = rating or (0, 0)
        colors = colour_order(product.variants)
        rank = {color: position for position, color in enumerate(colors)}

        def variant_order(v: ProductVariant) -> tuple:
            return rank[v.color], size_order(v.size)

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
            rating_avg=rating_average(total, count),
            rating_count=count,
            sold_count=sold,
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
                    url=self._storage.public_url(self._bucket, i.object_key),
                    color=i.color,
                    kind=i.kind,
                    position=i.position,
                )
                for i in shop_images(product.images, colors)
            ],
        )

    # ------------------------------------------------------------------ for ai_service

    async def get_variants(self, ids: Sequence[UUID]) -> list[VariantInfo]:
        """In the order asked, each once; unknown variants and products without a price are
        left out. Hidden products are told apart by `published`."""
        wanted = list(dict.fromkeys(ids))
        now = self._clock()
        async with self._uow_factory() as uow:
            found = {v.id: (v, p) for v, p in await VariantRepository(uow.session).get_many(wanted)}
            priced = {p.id: p.price for _, p in found.values() if p.price is not None}
            prices = await self._pricing.of_products(uow, priced, now)
            return [
                self._variant_info(*found[i], prices[found[i][1].id])
                for i in wanted
                if i in found and found[i][1].id in prices
            ]

    async def list_index_document_ids(self, source_type: SourceType) -> list[UUID]:
        """Every product or FAQ that exists, visible or not (ADR 0004)."""
        async with self._uow_factory() as uow:
            if source_type == SourceType.PRODUCT:
                return await ProductRepository(uow.session).ids()
            return await FaqRepository(uow.session).ids()

    async def get_index_document(self, source_type: SourceType, id: UUID) -> IndexDocument:
        """What the search index holds about one product or FAQ; 404 once it is deleted."""
        async with self._uow_factory() as uow:
            if source_type == SourceType.PRODUCT:
                product = await ProductRepository(uow.session).get_with_all(id)
                if product is not None:
                    return _product_document(product)
            else:
                faq = await FaqRepository(uow.session).get(id)
                if faq is not None:
                    return FaqDocument(
                        id=faq.id,
                        visible=faq.active,
                        kind=faq.kind,
                        question=faq.question,
                        answer=faq.answer,
                    )
        raise AppError("NOT_FOUND", f"No such {source_type.value.lower()}")

    def _variant_info(self, variant: ProductVariant, product: Product, price: int) -> VariantInfo:
        slot = Slot(product.category.slot)
        # ADR 0003: the flat lay of the colour, else its first photo; None for an accessory.
        found = TryOnPolicy().reference(slot, variant.color, product.images)
        reference = None
        if found is not None:
            reference = self._storage.public_url(self._bucket, found.object_key)
        return VariantInfo(
            variant_id=variant.id,
            product_id=product.id,
            product_name=product.name,
            slot=slot,
            color=variant.color,
            size=variant.size,
            effective_price=price,
            in_stock=variant.stock > 0,
            published=product.status == ProductStatus.PUBLISHED,
            try_on_enabled=product.try_on_enabled,
            tryon_image_url=reference,
        )


def _by_sku(variant: ProductVariant) -> str:
    return variant.sku


def _base(product: Product) -> int:
    assert product.price is not None  # published products have one (a table constraint)
    return product.price


def _product_document(product: Product) -> ProductDocument:
    return ProductDocument(
        id=product.id,
        visible=product.status == ProductStatus.PUBLISHED,
        name=product.name,
        name_vi=product.name_vi,
        category=product.category.name,
        material=product.material,
        description=product.description,
        colors=list(dict.fromkeys(v.color for v in sorted(product.variants, key=_by_sku))),
    )
