"""SeedService (B4 8-3; plan C2 section 2, plan C4 section 4): the catalog, the default settings,
and the provinces and wards.

Safe to run again: rows are never updated or removed, and products and FAQs are loaded only
into an empty table, so what staff edit or delete stays that way. Missing categories, size
charts and settings are added. Photos are uploaded first, then every row is written in one
transaction; what was added is announced after it (B5 6-2).

Provinces and wards are upserted by code: a new file renames units and moves coordinates, and a
unit missing from it stays, since addresses may point at it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from core_api.core.jobs import EventPublisher
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.admin_units import AdminUnits, AdminUnitsError
from core_api.domain.catalog import (
    DEFAULT_WEIGHT_GRAM,
    PRODUCTS_BUCKET,
    ImageKind,
    ProductStatus,
    Slot,
)
from core_api.domain.events import (
    CATALOG_STREAM,
    FAQ_CHANGED,
    PRODUCT_CHANGED,
    SETTINGS_STREAM,
    SETTINGS_UPDATED,
    Change,
)
from core_api.domain.seed import (
    CATALOG_DATE,
    PROMOTION_END,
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
from core_api.models.faqs import Faq
from core_api.models.settings import Setting, SettingHistory
from core_api.repositories.admin_units import AdminUnitRepository
from core_api.repositories.catalog import (
    CategoryRepository,
    ProductRepository,
    SizeChartRepository,
)
from core_api.repositories.faqs import FaqRepository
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
    faqs: int = 0
    settings: int = 0


@dataclass(frozen=True)
class AdminUnitReport:
    provinces_added: int
    wards_added: int
    updated: int  # provinces and wards whose name, province or coordinate changed


class SeedService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: ObjectStorage,
        events: EventPublisher,
        registry: SettingSchemaRegistry | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._events = events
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
            await self._faqs(uow, catalog, report)
            await self._settings(uow, report)
            await uow.commit()
        logger.info("Seed added %s", report)
        return report

    async def seed_admin_units(self, units: AdminUnits) -> AdminUnitReport:
        """Upsert provinces and wards by code in one transaction; never deletes a unit."""
        async with self._uow_factory() as uow:
            await uow.advisory_lock(SEED_LOCK)
            repo = AdminUnitRepository(uow.session)
            provinces = await repo.province_rows()
            wards = await repo.ward_rows()
            known = set(provinces) | {p.code for p in units.provinces}
            for ward in units.wards:
                if ward.province_code not in known:
                    raise AdminUnitsError(
                        f"Ward {ward.code}: no province {ward.province_code} in the file or table"
                    )
            new_provinces = [p for p in units.provinces if p.code not in provinces]
            new_wards = [w for w in units.wards if w.code not in wards]
            changed_provinces = [
                p for p in units.provinces if p.code in provinces and provinces[p.code] != (p.name,)
            ]
            changed_wards = [
                w
                for w in units.wards
                if w.code in wards and wards[w.code] != (w.province_code, w.name, w.lat, w.lng)
            ]
            await repo.upsert_provinces([*new_provinces, *changed_provinces])
            await repo.upsert_wards([*new_wards, *changed_wards])
            await uow.commit()
        report = AdminUnitReport(
            provinces_added=len(new_provinces),
            wards_added=len(new_wards),
            updated=len(changed_provinces) + len(changed_wards),
        )
        logger.info("Seed of provinces and wards: %s", report)
        return report

    async def _categories(
        self, uow: UnitOfWork, catalog: SeedCatalog, report: SeedReport
    ) -> dict[str, UUID]:
        repo = CategoryRepository(uow.session)
        ids = await repo.ids_by_slug()
        known = set(ids.values())
        for order, item in enumerate(catalog.categories):
            if item.slug not in ids:
                ids[item.slug] = seed_id("category", item.slug)
                if ids[item.slug] in known:  # seeded before and renamed since
                    continue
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
        """Archive key -> id; a chart is recognised by its name or by the seed's id."""
        repo = SizeChartRepository(uow.session)
        existing = await repo.ids_by_name()
        known = set(existing.values())
        ids: dict[str, UUID] = {}
        for item in catalog.size_charts:
            own = seed_id("size_chart", item.key)
            ids[item.key] = existing.get(item.name, own)
            if item.name not in existing and own not in known:
                await repo.add(SizeChart(id=own, name=item.name, measurements=item.measurements))
                report.size_charts += 1
        return ids

    async def _products(
        self,
        uow: UnitOfWork,
        catalog: SeedCatalog,
        categories: dict[str, UUID],
        charts: dict[str, UUID],
        report: SeedReport,
    ) -> None:
        if await ProductRepository(uow.session).any_exists():
            logger.info("The catalog has products already; none are added")
            return
        slots = {c.slug: c.slot for c in catalog.categories}
        for age, item in enumerate(newest_first(catalog)):
            product_id = seed_id("product", item.slug)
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
            data = {"product_id": str(product_id), "change": Change.CREATED.value}
            self._announce(uow, CATALOG_STREAM, PRODUCT_CHANGED, data)
        await uow.session.flush()

    async def _faqs(self, uow: UnitOfWork, catalog: SeedCatalog, report: SeedReport) -> None:
        repo = FaqRepository(uow.session)
        if await repo.any_exists():
            return
        for item in catalog.faqs:
            faq_id = seed_id("faq", item.key)
            await repo.add(
                Faq(id=faq_id, kind=item.kind, question=item.question, answer=item.answer)
            )
            report.faqs += 1
            data = {"faq_id": str(faq_id), "change": Change.CREATED.value}
            self._announce(uow, CATALOG_STREAM, FAQ_CHANGED, data)

    def _announce(self, uow: UnitOfWork, stream: str, type: str, data: dict[str, str]) -> None:
        uow.after_commit(lambda: self._events.publish(stream, type, data))

    async def _settings(self, uow: UnitOfWork, report: SeedReport) -> None:
        settings = SettingRepository(uow.session)
        history = SettingHistoryRepository(uow.session)
        existing = await settings.values()
        for key, value in self._registry.defaults().items():
            if key not in existing:
                await settings.add(Setting(key=key, value=value))
                await history.add(SettingHistory(setting_key=key, new_value=value))
                report.settings += 1
                self._announce(uow, SETTINGS_STREAM, SETTINGS_UPDATED, {"key": key})


def _variants(item: SeedProduct) -> list[ProductVariant]:
    return [
        ProductVariant(
            id=seed_id("variant", v.sku),
            sku=v.sku,
            color=v.color,
            color_hex=v.color_hex,
            size=v.size,
            weight_gram=DEFAULT_WEIGHT_GRAM[item.category],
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
