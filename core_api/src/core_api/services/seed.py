"""SeedService (B4 8-3; plan C2 section 2): the catalog and the default settings.

Safe to run again: a row is added when its natural key is missing and is never updated or
removed, so edits made since survive. Photos are uploaded first, then every row is written in
one transaction.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import PRODUCTS_BUCKET, ImageKind, ProductStatus, Slot
from core_api.domain.seed import (
    CATALOG_DATE,
    PROMOTION_END,
    WEIGHT_GRAM,
    SeedCatalog,
    SeedProduct,
    newest_first,
    seed_id,
)
from core_api.domain.settings import SettingSchemaRegistry
from core_api.models.catalog import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
    Promotion,
    SizeChart,
)
from core_api.models.settings import Setting, SettingHistory
from core_api.repositories.catalog import (
    CategoryRepository,
    ProductRepository,
    SizeChartRepository,
)
from core_api.repositories.settings import SettingHistoryRepository, SettingRepository

logger = logging.getLogger(__name__)

SEED_LOCK = 0x6D697272  # one seed at a time (UnitOfWork.advisory_lock)


@dataclass
class SeedReport:
    """What this run added."""

    photos: int = 0
    categories: int = 0
    size_charts: int = 0
    products: int = 0
    settings: int = 0


class SeedService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: ObjectStorage,
        registry: SettingSchemaRegistry | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._registry = registry or SettingSchemaRegistry()

    async def seed(self, catalog: SeedCatalog) -> SeedReport:
        report = SeedReport()
        # Before the rows, so no product ever points at a missing photo. Same key, same bytes.
        for key, content in catalog.photos.items():
            await self._storage.put(PRODUCTS_BUCKET, key, content, "image/webp")
            report.photos += 1
        async with self._uow_factory() as uow:
            await uow.advisory_lock(SEED_LOCK)
            categories = await self._categories(uow, catalog, report)
            charts = await self._size_charts(uow, catalog, report)
            await self._products(uow, catalog, categories, charts, report)
            await self._settings(uow, report)
            await uow.commit()
        logger.info("Seed added %s", report)
        return report

    async def _categories(
        self, uow: UnitOfWork, catalog: SeedCatalog, report: SeedReport
    ) -> dict[str, UUID]:
        repo = CategoryRepository(uow.session)
        ids = await repo.ids_by_slug()
        for order, item in enumerate(catalog.categories):
            if item.slug not in ids:
                ids[item.slug] = seed_id("category", item.slug)
                await repo.add(
                    Category(
                        id=ids[item.slug],
                        # No column for the menu order: the creation time keeps it.
                        created_at=CATALOG_DATE + timedelta(minutes=order),
                        name=item.name,
                        slug=item.slug,
                        slot=item.slot,
                    )
                )
                report.categories += 1
        return ids

    async def _size_charts(
        self, uow: UnitOfWork, catalog: SeedCatalog, report: SeedReport
    ) -> dict[str, UUID]:
        """Archive key -> id; a chart is recognised by its name."""
        repo = SizeChartRepository(uow.session)
        existing = await repo.ids_by_name()
        ids: dict[str, UUID] = {}
        for item in catalog.size_charts:
            if item.name not in existing:
                existing[item.name] = seed_id("size_chart", item.key)
                await repo.add(
                    SizeChart(
                        id=existing[item.name], name=item.name, measurements=item.measurements
                    )
                )
                report.size_charts += 1
            ids[item.key] = existing[item.name]
        return ids

    async def _products(
        self,
        uow: UnitOfWork,
        catalog: SeedCatalog,
        categories: dict[str, UUID],
        charts: dict[str, UUID],
        report: SeedReport,
    ) -> None:
        taken = await ProductRepository(uow.session).slugs_and_ids()
        slots = {c.slug: c.slot for c in catalog.categories}
        for age, item in enumerate(newest_first(catalog)):
            product_id = seed_id("product", item.slug)
            if item.slug in taken or product_id in taken:  # perhaps renamed since
                continue
            uow.session.add(
                Product(
                    id=product_id,
                    created_at=CATALOG_DATE - timedelta(minutes=age),
                    category_id=categories[item.category],
                    size_chart_id=charts.get(item.size_chart) if item.size_chart else None,
                    name=item.name,
                    name_vi=item.name_vi,
                    slug=item.slug,
                    description=item.description,
                    material=item.material,
                    price=item.price,
                    status=ProductStatus.PUBLISHED,
                    try_on_enabled=slots[item.category] != Slot.ACCESSORY,
                    variants=_variants(item),
                    images=_images(item),
                )
            )
            await uow.session.flush()
            if item.sale_price is not None:
                uow.session.add(
                    Promotion(
                        id=seed_id("promotion", item.slug),
                        product_id=product_id,
                        sale_price=item.sale_price,
                        starts_at=CATALOG_DATE,
                        ends_at=PROMOTION_END,
                    )
                )
            report.products += 1
        await uow.session.flush()

    async def _settings(self, uow: UnitOfWork, report: SeedReport) -> None:
        settings = SettingRepository(uow.session)
        history = SettingHistoryRepository(uow.session)
        existing = await settings.values()
        for key, value in self._registry.defaults().items():
            if key not in existing:
                await settings.add(Setting(key=key, value=value))
                await history.add(SettingHistory(setting_key=key, new_value=value))
                report.settings += 1


def _variants(item: SeedProduct) -> list[ProductVariant]:
    return [
        ProductVariant(
            id=seed_id("variant", v.sku),
            sku=v.sku,
            color=v.color,
            color_hex=v.color_hex,
            size=v.size,
            weight_gram=WEIGHT_GRAM[item.category],
            stock=v.stock,
        )
        for v in item.variants
    ]


def _images(item: SeedProduct) -> list[ProductImage]:
    positions: dict[str | None, int] = {}
    images = []
    for image in item.images:
        position = positions.get(image.color, 0)
        positions[image.color] = position + 1
        images.append(
            ProductImage(
                id=seed_id("image", item.slug, image.object_key),
                color=image.color,
                kind=ImageKind.MODEL,
                object_key=image.object_key,
                position=position,
            )
        )
    return images
