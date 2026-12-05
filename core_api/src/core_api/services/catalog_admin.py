"""Managing the catalog (B6 3-2 `CatalogService`; UC17, UC18; plan C8 sections 1 to 4).

Every write is one unit of work: lock the product row, check, write, `updated_at`, one audit
line, then at most one `product.changed` after the commit, and only when the search index
document or the visibility changed (plan C8 rule 4, D16). Photos are written to storage before
their row and removed again when the transaction does not commit (rule 2); a removed photo's
object goes after the commit, unless another row still shows it (rule 6).

`CatalogService` takes these methods from `ProductAdmin`; `PricingService` shares the helpers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.core.errors import AppError, FieldError
from core_api.core.jobs import EventPublisher
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import (
    DEFAULT_WEIGHT_GRAM,
    MAX_IMAGES_PER_COLOUR,
    FileValidator,
    ImageKind,
    ImageRejected,
    Missing,
    ProductStatus,
    PublishPolicy,
    Slot,
    TryOnPolicy,
    TryOnRefusal,
    colour_order,
    next_sku,
    numbered_slug,
    ordered_images,
    size_order,
    sku_number,
    slugify,
    to_webp,
)
from core_api.domain.events import CATALOG_STREAM, PRODUCT_CHANGED, Change
from core_api.domain.inventory import LedgerReason, StockPolicy
from core_api.domain.pricing import PriceCalculator
from core_api.models.catalog import Category, Product, ProductImage, ProductVariant, SizeChart
from core_api.repositories.catalog import (
    CategoryRepository,
    ImageRepository,
    ProductRepository,
    PromotionRepository,
    SizeChartRepository,
    VariantRepository,
)
from core_api.repositories.orders import LedgerRepository
from core_api.schemas.admin_catalog import (
    AdminCategory,
    AdminImage,
    AdminImageList,
    AdminProduct,
    AdminProductRow,
    AdminVariant,
    ColourOut,
    ImagePatch,
    ProductCreate,
    ProductPatch,
    SizeChartList,
    SizeChartRef,
    VariantCreate,
    VariantPatch,
)
from core_api.schemas.settings import SizeChartDetail, SizeChartPut

logger = logging.getLogger(__name__)

SKU_LOCK = 0x6D72534B  # one SKU numbering at a time (plan C8 rule 9)
_SLUG_TRIES = 50
_INITIAL_STOCK_NOTE = "Nhập ban đầu"
_INDEXED = ("name", "name_vi", "description", "material", "category_id")  # rule 4

_PUBLISH = PublishPolicy()
_TRY_ON = TryOnPolicy()


# --------------------------------------------------------------------------- shared helpers


def _chart(chart: SizeChart) -> SizeChartDetail:
    return SizeChartDetail(id=chart.id, name=chart.name, measurements=chart.measurements)


def audit(actor: CurrentUser, action: str, product_id: UUID, fields: Iterable[str] = ()) -> None:
    """D17: a structured log line per write; no table holds it."""
    line = {
        "actor_id": str(actor.id),
        "role": str(actor.role),
        "action": action,
        "product_id": str(product_id),
        "fields": sorted(fields),
    }
    logger.info("catalog.audit %s", json.dumps(line, ensure_ascii=False))


def announce(uow: UnitOfWork, events: EventPublisher, product_id: UUID, change: Change) -> None:
    data = {"product_id": str(product_id), "change": change.value}
    uow.after_commit(lambda: events.publish(CATALOG_STREAM, PRODUCT_CHANGED, data))


async def lock_product(uow: UnitOfWork, product_id: UUID) -> Product:
    product = await ProductRepository(uow.session).get_locked(product_id)
    if product is None:
        raise AppError("NOT_FOUND", "No such product")
    return product


def invalid(field: str, message: str) -> AppError:
    return AppError("VALIDATION_ERROR", errors=[FieldError(field, message)])


def not_publishable(missing: Sequence[Missing]) -> AppError:
    return AppError(
        "NOT_PUBLISHABLE",
        f"Missing: {', '.join(missing)}",
        extensions={"missing": [m.value for m in missing]},
    )


def check_publishable(product: Product) -> None:
    missing = _PUBLISH.check(product, product.variants, product.images)
    if missing:
        raise not_publishable(missing)


def _unique_violation(exc: IntegrityError) -> AppError | None:
    """The B5 code of a unique constraint the database refused (D6)."""
    text = str(exc.orig)
    if "uq_products_slug" in text:
        return AppError("SLUG_TAKEN", "The slug is used by another product")
    if "uq_product_variants_sku" in text:
        return AppError("SKU_TAKEN", "The SKU is used by another variant")
    if "uq_product_variants_product_id_color_size" in text:
        return invalid("size", "Đã có biến thể cùng màu và size")
    return None


async def _flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        mapped = _unique_violation(exc)
        if mapped is None:
            raise
        raise mapped from exc


def _group(images: Iterable[ProductImage], colour: str | None) -> list[ProductImage]:
    """The photos of one colour (None: of every colour) in their order."""
    return sorted(
        (i for i in images if i.color == colour), key=lambda i: (i.position, i.object_key)
    )


def _place(group: list[ProductImage], image: ProductImage, position: int | None) -> None:
    """Put `image` at `position` of its colour (the end when None) and number them 0..n-1."""
    group = [i for i in group if i is not image]
    group.insert(len(group) if position is None else min(position, len(group)), image)
    _renumber(group)


def _renumber(group: Sequence[ProductImage]) -> None:
    for position, image in enumerate(group):
        image.position = position


def _same_colour(colours: Iterable[str], wanted: str) -> str | None:
    """The product's spelling of a colour typed in another case."""
    return next((c for c in colours if c.casefold() == wanted.casefold()), None)


# --------------------------------------------------------------------------- answers


class AdminProductView:
    """Builds the Staff shapes of plan C8 section 2 from loaded rows."""

    def __init__(
        self, storage: ObjectStorage, bucket: str, calculator: PriceCalculator | None = None
    ) -> None:
        self._storage = storage
        self._bucket = bucket
        self._calculator = calculator or PriceCalculator()

    def url(self, key: str) -> str:
        return self._storage.public_url(self._bucket, key)

    async def rows(
        self, session: AsyncSession, products: Sequence[Product], at: datetime
    ) -> list[AdminProductRow]:
        prices = await self._prices(session, products, at)
        return [self._row(p, prices.get(p.id)) for p in products]

    async def product(self, session: AsyncSession, product: Product, at: datetime) -> AdminProduct:
        [row] = await self.rows(session, [product], at)
        history = await VariantRepository(session).has_history([v.id for v in product.variants])
        colours = colour_order(product.variants)
        references = self.references(product)
        hexes: dict[str, str | None] = {}
        for variant in sorted(product.variants, key=lambda v: v.sku):
            hexes.setdefault(variant.color, variant.color_hex)
        slot = Slot(product.category.slot)
        chart = product.size_chart
        return AdminProduct(
            **row.model_dump(),
            description=product.description,
            material=product.material,
            size_chart=SizeChartRef(id=chart.id, name=chart.name) if chart else None,
            variants=[self.variant(v, v.id in history) for v in self._variants(product)],
            images=self.images(product, references),
            colours=[
                ColourOut(
                    color=c,
                    color_hex=hexes[c],
                    has_reference=_TRY_ON.reference(slot, c, product.images) is not None,
                )
                for c in colours
            ],
            publish_missing=_PUBLISH.check(product, product.variants, product.images),
            can_delete=not history,
        )

    def variant(self, variant: ProductVariant, has_history: bool) -> AdminVariant:
        return AdminVariant(
            id=variant.id,
            sku=variant.sku,
            color=variant.color,
            color_hex=variant.color_hex,
            size=variant.size,
            weight_gram=variant.weight_gram,
            stock=variant.stock,
            has_history=has_history,
        )

    def images(self, product: Product, references: set[UUID] | None = None) -> list[AdminImage]:
        references = self.references(product) if references is None else references
        return [
            self.image(i, i.id in references)
            for i in ordered_images(product.images, colour_order(product.variants))
        ]

    def image(self, image: ProductImage, is_reference: bool) -> AdminImage:
        return AdminImage(
            id=image.id,
            url=self.url(image.object_key),
            color=image.color,
            kind=image.kind,
            position=image.position,
            is_tryon_reference=is_reference,
        )

    @staticmethod
    def references(product: Product) -> set[UUID]:
        """The photos some colour is tried on from (ADR 0003)."""
        slot = Slot(product.category.slot)
        found = (_TRY_ON.reference(slot, c, product.images) for c in colour_order(product.variants))
        return {image.id for image in found if image is not None}

    def _row(self, product: Product, effective: int | None) -> AdminProductRow:
        images = ordered_images(product.images, colour_order(product.variants))
        on_sale = effective is not None and product.price is not None and effective < product.price
        category = product.category
        return AdminProductRow(
            id=product.id,
            slug=product.slug,
            name=product.name,
            name_vi=product.name_vi,
            category=AdminCategory(slug=category.slug, name=category.name, slot=category.slot),
            status=product.status,
            price=product.price,
            sale_price=effective if on_sale else None,
            try_on_enabled=product.try_on_enabled,
            ai_generated=product.ai_generated,
            variant_count=len(product.variants),
            stock_total=sum(v.stock for v in product.variants),
            thumbnail_url=self.url(images[0].object_key) if images else None,
            updated_at=product.updated_at,
        )

    @staticmethod
    def _variants(product: Product) -> list[ProductVariant]:
        rank = {c: n for n, c in enumerate(colour_order(product.variants))}
        return sorted(product.variants, key=lambda v: (rank[v.color], size_order(v.size)))

    async def _prices(
        self, session: AsyncSession, products: Sequence[Product], at: datetime
    ) -> dict[UUID, int]:
        """Through PriceCalculator, like every price shown (B6 3-2)."""
        priced = {p.id: p.price for p in products if p.price is not None}
        if not priced:
            return {}
        by_product: dict[UUID, list] = {}
        for promotion in await PromotionRepository(session).active_for(list(priced), at):
            by_product.setdefault(promotion.product_id, []).append(promotion)
        return {
            id: self._calculator.effective_price(base, by_product.get(id, ()), at)
            for id, base in priced.items()
        }


# --------------------------------------------------------------------------- the service part


class ProductAdmin:
    """The Staff methods of `CatalogService` (B6 3-2)."""

    _uow_factory: Callable[[], UnitOfWork]
    _storage: ObjectStorage
    _events: EventPublisher
    _bucket: str
    _clock: Callable[[], datetime]
    _view: AdminProductView
    _files: FileValidator

    # ------------------------------------------------------------------ reading

    async def admin_list(
        self,
        q: str,
        categories: Sequence[str],
        status: ProductStatus | None,
        priced: bool | None,
        page: int,
        page_size: int,
    ) -> Page[AdminProductRow]:
        now = self._clock()
        async with self._uow_factory() as uow:
            found = await ProductRepository(uow.session).admin_search(
                q, categories, status, priced, page, page_size
            )
            rows = await self._view.rows(uow.session, found.items, now)
        return Page(rows, found.page, found.page_size, found.total)

    async def admin_get(self, product_id: UUID) -> AdminProduct:
        now = self._clock()
        async with self._uow_factory() as uow:
            product = await ProductRepository(uow.session).get_for_staff(product_id)
            if product is None:
                raise AppError("NOT_FOUND", "No such product")
            return await self._view.product(uow.session, product, now)

    async def list_size_charts(self) -> SizeChartList:
        async with self._uow_factory() as uow:
            charts = await SizeChartRepository(uow.session).list()
            return SizeChartList(items=[SizeChartRef(id=c.id, name=c.name) for c in charts])

    async def get_size_chart(self, chart_id: UUID) -> SizeChartDetail:
        async with self._uow_factory() as uow:
            chart = await SizeChartRepository(uow.session).get(chart_id)
            if chart is None:
                raise AppError("NOT_FOUND", "No such size chart")
            return _chart(chart)

    async def update_size_chart(
        self, chart_id: UUID, cmd: SizeChartPut, actor: CurrentUser
    ) -> SizeChartDetail:
        """Admin, in the settings screen (plan C9 D23): a log line, no history. Product pages
        read the chart live, and no index document holds it, so no event is sent."""
        async with self._uow_factory() as uow:
            chart = await SizeChartRepository(uow.session).get_locked(chart_id)
            if chart is None:
                raise AppError("NOT_FOUND", "No such size chart")
            chart.name = cmd.name
            chart.measurements = cmd.measurements.model_dump()
            out = _chart(chart)
            await uow.commit()
        line = {
            "actor_id": str(actor.id),
            "role": str(actor.role),
            "action": "size_chart.update",
            "size_chart_id": str(chart_id),
        }
        logger.info("catalog.audit %s", json.dumps(line, ensure_ascii=False))
        return out

    # ------------------------------------------------------------------ products (UC17.1, 17.2)

    async def create_product(self, cmd: ProductCreate, actor: CurrentUser) -> AdminProduct:
        """HIDDEN and without a price (UC17.1)."""
        async with self._uow_factory() as uow:
            session = uow.session
            category = await self._category(session, cmd.category)
            await self._check_chart(session, cmd.size_chart_id)
            product = Product(
                category_id=category.id,
                size_chart_id=cmd.size_chart_id,
                name=cmd.name,
                name_vi=cmd.name_vi,
                slug=await self._free_slug(session, cmd.slug, cmd.name),
                description=cmd.description,
                material=cmd.material,
                status=ProductStatus.HIDDEN,
                try_on_enabled=False,
                ai_generated=cmd.ai_generated,
                updated_at=self._clock(),
            )
            session.add(product)
            await _flush(session)
            product_id = product.id
            audit(actor, "product.create", product_id, cmd.model_fields_set)
            announce(uow, self._events, product_id, Change.CREATED)
            await uow.commit()
        return await self.admin_get(product_id)

    async def update_product(
        self, product_id: UUID, cmd: ProductPatch, actor: CurrentUser
    ) -> AdminProduct:
        """`status` hides or shows a priced product (D2); `slug` changes only while hidden
        (D8); an ACCESSORY category switches try-on off."""
        changes = cmd.model_dump(exclude_unset=True)
        async with self._uow_factory() as uow:
            product = await lock_product(uow, product_id)
            indexed = [getattr(product, name) for name in _INDEXED]
            status = product.status
            await self._apply(uow.session, product, changes)
            if product.status != status and product.status == ProductStatus.PUBLISHED:
                check_publishable(product)
            product.updated_at = self._clock()
            await _flush(uow.session)
            audit(actor, "product.update", product_id, changes)
            if product.status != status:
                announce(uow, self._events, product_id, Change.VISIBILITY)
            elif [getattr(product, name) for name in _INDEXED] != indexed:
                announce(uow, self._events, product_id, Change.UPDATED)
            await uow.commit()
        return await self.admin_get(product_id)

    async def delete_product(self, product_id: UUID, actor: CurrentUser) -> None:
        """Only without order lines or ledger rows (D5); its photos go after the commit."""
        async with self._uow_factory() as uow:
            session = uow.session
            product = await lock_product(uow, product_id)
            if await ProductRepository(session).has_history(product_id):
                raise AppError("PRODUCT_HAS_ORDERS", "The product has orders or stock history")
            keys = {image.object_key for image in product.images}
            await session.delete(product)
            await session.flush()
            await self._forget_unused(uow, keys)
            audit(actor, "product.delete", product_id)
            announce(uow, self._events, product_id, Change.DELETED)
            await uow.commit()

    async def _apply(self, session: AsyncSession, product: Product, changes: dict) -> None:
        if "slug" in changes and changes["slug"] != product.slug:
            if product.status != ProductStatus.HIDDEN:
                raise invalid("slug", "Chỉ đổi được đường dẫn khi sản phẩm đang ẩn")
            if await ProductRepository(session).slug_exists(changes["slug"]):
                raise AppError("SLUG_TAKEN", "The slug is used by another product")
            product.slug = changes["slug"]
        if "category" in changes:
            category = await self._category(session, changes["category"])
            product.category_id, product.category = category.id, category
            if category.slot == Slot.ACCESSORY:
                product.try_on_enabled = False  # B4: an accessory is never tried on
        if "size_chart_id" in changes:
            await self._check_chart(session, changes["size_chart_id"])
            product.size_chart_id = changes["size_chart_id"]
        for name in ("name", "name_vi", "description", "material", "ai_generated", "status"):
            if name in changes:
                setattr(product, name, changes[name])

    @staticmethod
    async def _category(session: AsyncSession, slug: str) -> Category:
        category = await CategoryRepository(session).by_slug(slug)
        if category is None:
            raise invalid("category", "Không có danh mục này")
        return category

    @staticmethod
    async def _check_chart(session: AsyncSession, chart_id: UUID | None) -> None:
        if chart_id is not None and await SizeChartRepository(session).get(chart_id) is None:
            raise invalid("size_chart_id", "Không có bảng size này")

    @staticmethod
    async def _free_slug(session: AsyncSession, typed: str | None, name: str) -> str:
        """A typed slug must be free; one made from the name gets -2, -3... (D8)."""
        products = ProductRepository(session)
        if typed is not None:
            if await products.slug_exists(typed):
                raise AppError("SLUG_TAKEN", "The slug is used by another product")
            return typed
        base = slugify(name)
        for n in range(1, _SLUG_TRIES + 1):
            if not await products.slug_exists(candidate := numbered_slug(base, n)):
                return candidate
        return numbered_slug(base, uuid.uuid4().int % 1_000_000)

    # ------------------------------------------------------------------ variants (UC17.3)

    async def add_variant(
        self, product_id: UUID, cmd: VariantCreate, actor: CurrentUser
    ) -> AdminVariant:
        """An existing colour gives its hex; the SKU is generated when left out (D7); a stock
        above 0 is a receipt "Nhập ban đầu" in the ledger, by the actor (rule 8)."""
        async with self._uow_factory() as uow:
            session = uow.session
            product = await lock_product(uow, product_id)
            colours = colour_order(product.variants)
            colour = _same_colour(colours, cmd.color) or cmd.color
            self._check_pair(product, colour, cmd.size)
            hex_ = self._colour_hex(product, colour, cmd.color_hex)
            weight = cmd.weight_gram or DEFAULT_WEIGHT_GRAM.get(product.category.slug)
            if weight is None:
                raise invalid("weight_gram", "Nhập cân nặng của biến thể")
            variant = await self._insert_variant(
                uow, product, cmd.sku, (colour, cmd.size, hex_, weight)
            )
            if cmd.stock > 0:
                draft = StockPolicy().adjust(
                    variant,
                    cmd.stock,
                    reason=LedgerReason.RECEIVE,
                    actor_id=actor.id,
                    note=_INITIAL_STOCK_NOTE,
                )
                await session.flush()
                await LedgerRepository(session).add_all([draft])
            product.updated_at = self._clock()
            await _flush(session)
            audit(actor, "variant.create", product_id, cmd.model_fields_set)
            if colour not in colours:
                announce(uow, self._events, product_id, Change.UPDATED)  # a new colour
            out = self._view.variant(variant, has_history=cmd.stock > 0)
            await uow.commit()
        return out

    async def update_variant(
        self, variant_id: UUID, cmd: VariantPatch, actor: CurrentUser
    ) -> AdminVariant:
        """A new hex goes to every variant of the colour; colour and size change only without
        history."""
        changes = cmd.model_dump(exclude_unset=True)
        async with self._uow_factory() as uow:
            session = uow.session
            product, variant = await self._locked_variant(uow, variant_id)
            history = variant_id in await VariantRepository(session).has_history([variant_id])
            colours = colour_order(product.variants)
            await self._change_variant(session, product, variant, changes, history)
            if product.status == ProductStatus.PUBLISHED:
                check_publishable(product)
            product.updated_at = self._clock()
            await _flush(session)
            audit(actor, "variant.update", product.id, changes)
            if set(colour_order(product.variants)) != set(colours):
                announce(uow, self._events, product.id, Change.UPDATED)
            out = self._view.variant(variant, history)
            await uow.commit()
        return out

    async def delete_variant(self, variant_id: UUID, actor: CurrentUser) -> None:
        """Refused with history (D5) and for the last variant of a shown product (D3)."""
        async with self._uow_factory() as uow:
            session = uow.session
            product, variant = await self._locked_variant(uow, variant_id)
            if await VariantRepository(session).has_history([variant_id]):
                raise AppError("PRODUCT_HAS_ORDERS", "The variant has orders or stock history")
            colours = colour_order(product.variants)
            product.variants.remove(variant)
            if product.status == ProductStatus.PUBLISHED:
                check_publishable(product)
            product.updated_at = self._clock()
            await session.flush()
            audit(actor, "variant.delete", product.id, [str(variant_id)])
            if set(colour_order(product.variants)) != set(colours):
                announce(uow, self._events, product.id, Change.UPDATED)
            await uow.commit()

    async def _locked_variant(
        self, uow: UnitOfWork, variant_id: UUID
    ) -> tuple[Product, ProductVariant]:
        found = await VariantRepository(uow.session).get(variant_id)
        if found is not None:
            product = await lock_product(uow, found.product_id)
            for variant in product.variants:
                if variant.id == variant_id:
                    return product, variant
        raise AppError("NOT_FOUND", "No such variant")

    async def _change_variant(
        self,
        session: AsyncSession,
        product: Product,
        variant: ProductVariant,
        changes: dict[str, Any],
        history: bool,
    ) -> None:
        others = [v for v in product.variants if v is not variant]
        colour = changes.get("color", variant.color)
        colour = _same_colour(colour_order(others), colour) or colour
        size = changes.get("size", variant.size)
        if (colour, size) != (variant.color, variant.size):
            if history:
                raise AppError("PRODUCT_HAS_ORDERS", "Colour and size of a sold variant stay")
            self._check_pair(product, colour, size, but=variant)
            if colour != variant.color and "color_hex" not in changes:
                variant.color_hex = self._colour_hex(product, colour, variant.color_hex, variant)
            variant.color, variant.size = colour, size
        if "sku" in changes and changes["sku"] != variant.sku:
            if await VariantRepository(session).sku_exists(changes["sku"]):
                raise AppError("SKU_TAKEN", "The SKU is used by another variant")
            variant.sku = changes["sku"]
        if "weight_gram" in changes:
            variant.weight_gram = changes["weight_gram"]
        if "color_hex" in changes:
            for same in product.variants:
                if same.color == variant.color:
                    same.color_hex = changes["color_hex"]

    @staticmethod
    def _check_pair(
        product: Product, colour: str, size: str, but: ProductVariant | None = None
    ) -> None:
        """D6: one variant per colour and size."""
        for v in product.variants:
            if v is not but and v.color == colour and v.size.casefold() == size.casefold():
                raise invalid("size", "Đã có biến thể cùng màu và size")

    @staticmethod
    def _colour_hex(
        product: Product, colour: str, typed: str | None, but: ProductVariant | None = None
    ) -> str | None:
        """The hex the colour has; a colour without one takes the typed hex everywhere."""
        same = [v for v in product.variants if v.color == colour and v is not but]
        known = next((v.color_hex for v in sorted(same, key=lambda v: v.sku) if v.color_hex), None)
        if known is not None:
            return known
        for v in same:
            v.color_hex = typed
        return typed

    async def _insert_variant(
        self,
        uow: UnitOfWork,
        product: Product,
        typed: str | None,
        fields: tuple[str, str, str | None, int],
    ) -> ProductVariant:
        """Inserted at once, so SKU clashes show here; a generated SKU that another request
        took meanwhile is generated again once (rule 9)."""
        session = uow.session
        colour, size, hex_, weight = fields
        if typed is not None and await VariantRepository(session).sku_exists(typed):
            raise AppError("SKU_TAKEN", "The SKU is used by another variant")
        for attempt in (1, 2):
            sku = typed or await self._new_sku(uow, product, colour, size)
            variant = ProductVariant(
                product_id=product.id,
                sku=sku,
                color=colour,
                color_hex=hex_,
                size=size,
                weight_gram=weight,
                stock=0,
            )
            try:
                async with session.begin_nested():
                    session.add(variant)
                    await session.flush()
            except IntegrityError as exc:
                mapped = _unique_violation(exc)
                if mapped is None:
                    raise
                if typed is not None or attempt == 2 or mapped.code != "SKU_TAKEN":
                    raise mapped from exc
                continue
            product.variants.append(variant)
            return variant
        raise AssertionError("unreachable")

    @staticmethod
    async def _new_sku(uow: UnitOfWork, product: Product, colour: str, size: str) -> str:
        """`MR###-C#-SIZE`: the product keeps the number of its first generated SKU, else the
        next free one; the colour its place in the colour order (D7)."""
        await uow.advisory_lock(SKU_LOCK)
        session = uow.session
        numbers = [n for v in product.variants if (n := sku_number(v.sku)) is not None]
        number = min(numbers) if numbers else await ProductRepository(session).max_sku_number() + 1
        colours = colour_order(product.variants)
        index = colours.index(colour) + 1 if colour in colours else len(colours) + 1
        base = next_sku(number, index, size)
        variants = VariantRepository(session)
        for n in range(1, _SLUG_TRIES + 1):
            candidate = base if n == 1 else f"{base}-{n}"[:50]
            if not await variants.sku_exists(candidate):
                return candidate
        return f"{base[:40]}-{uuid.uuid4().hex[:6].upper()}"

    # ------------------------------------------------------------------ photos (UC17.3)

    async def upload_image(
        self,
        product_id: UUID,
        data: bytes,
        content_type: str | None,
        kind: ImageKind,
        color: str | None,
        position: int | None,
        actor: CurrentUser,
    ) -> AdminImage:
        """Checked, re-encoded to WebP, stored under a random key before its row, and removed
        again unless the row is committed (rule 2)."""
        try:
            self._files.validate(data, content_type)
            webp = await asyncio.to_thread(to_webp, data)
        except ImageRejected as exc:
            raise _rejected(exc) from exc
        key = f"uploads/{product_id}/{uuid.uuid4()}.webp"
        committed = False
        async with self._uow_factory() as uow:
            product = await lock_product(uow, product_id)
            colour = self._photo_colour(product, color)
            group = _group(product.images, colour)
            if len(group) >= MAX_IMAGES_PER_COLOUR:
                raise invalid("file", f"Tối đa {MAX_IMAGES_PER_COLOUR} ảnh cho mỗi màu")
            await self._storage.put(self._bucket, key, webp, "image/webp")
            try:
                image = ProductImage(color=colour, kind=kind, object_key=key, position=0)
                product.images.append(image)
                _place(group, image, position)
                product.updated_at = self._clock()
                await uow.session.flush()
                audit(actor, "image.create", product_id, [str(image.id)])
                out = self._view.image(image, image.id in self._view.references(product))
                await uow.commit()
                committed = True
            finally:
                if not committed:
                    await self._storage.delete(self._bucket, key)
        return out

    async def update_image(
        self, image_id: UUID, cmd: ImagePatch, actor: CurrentUser
    ) -> AdminImageList:
        """Moves a photo within its colour or to another one; both are numbered 0..n-1. The
        answer lists every photo of the product."""
        changes = cmd.model_dump(exclude_unset=True)
        async with self._uow_factory() as uow:
            product, image = await self._locked_image(uow, image_id)
            missing = self._try_on_missing(product)
            colour = image.color
            if "color" in changes:
                colour = self._photo_colour(product, changes["color"])
            if "kind" in changes:
                image.kind = changes["kind"]
            group = _group(product.images, colour)
            if colour != image.color:
                if len(group) >= MAX_IMAGES_PER_COLOUR:
                    raise invalid("color", f"Tối đa {MAX_IMAGES_PER_COLOUR} ảnh cho mỗi màu")
                _renumber([i for i in _group(product.images, image.color) if i is not image])
                image.color = colour
            position = changes.get("position", group.index(image) if image in group else None)
            _place(group, image, position)
            self._check_photos(product, missing)
            product.updated_at = self._clock()
            await uow.session.flush()
            audit(actor, "image.update", product.id, changes)
            out = AdminImageList(items=self._view.images(product))
            await uow.commit()
        return out

    async def delete_image(self, image_id: UUID, actor: CurrentUser) -> None:
        """Refused for the last reference of a colour while try-on is on (D4) and for the last
        photo of a shown product (D3)."""
        async with self._uow_factory() as uow:
            product, image = await self._locked_image(uow, image_id)
            missing = self._try_on_missing(product)
            product.images.remove(image)
            _renumber(_group(product.images, image.color))
            self._check_photos(product, missing)
            product.updated_at = self._clock()
            await uow.session.flush()
            await self._forget_unused(uow, {image.object_key})
            audit(actor, "image.delete", product.id, [str(image_id)])
            await uow.commit()

    async def _locked_image(self, uow: UnitOfWork, image_id: UUID) -> tuple[Product, ProductImage]:
        found = await ImageRepository(uow.session).get(image_id)
        if found is not None:
            product = await lock_product(uow, found.product_id)
            for image in product.images:
                if image.id == image_id:
                    return product, image
        raise AppError("NOT_FOUND", "No such image")

    @staticmethod
    def _photo_colour(product: Product, color: str | None) -> str | None:
        """None (every colour) or one of the variants' colours."""
        if color is None:
            return None
        known = _same_colour(colour_order(product.variants), color)
        if known is None:
            raise invalid("color", "Màu này chưa có biến thể nào")
        return known

    @staticmethod
    def _try_on_missing(product: Product) -> set[str] | None:
        """The colours without a reference now, while try-on is on."""
        if not product.try_on_enabled:
            return None
        slot = Slot(product.category.slot)
        return set(_TRY_ON.missing_colours(slot, colour_order(product.variants), product.images))

    @staticmethod
    def _check_photos(product: Product, missing_before: set[str] | None) -> None:
        """No colour loses its reference while try-on is on (D4); a shown product keeps a
        photo (D3)."""
        if missing_before is not None:
            slot = Slot(product.category.slot)
            now = _TRY_ON.missing_colours(slot, colour_order(product.variants), product.images)
            lost = [c for c in now if c not in missing_before]
            if lost:
                raise flat_lay_required(TryOnRefusal.MISSING_REFERENCE, lost)
        if product.status == ProductStatus.PUBLISHED:
            check_publishable(product)

    async def _forget_unused(self, uow: UnitOfWork, keys: Iterable[str]) -> None:
        """After the commit, remove the objects no row shows any more (rule 6)."""
        images = ImageRepository(uow.session)
        unused = [key for key in sorted(keys) if not await images.key_in_use(key)]
        if unused:
            uow.after_commit(lambda: self._remove_objects(unused))

    async def _remove_objects(self, keys: Sequence[str]) -> None:
        for key in keys:
            try:
                await self._storage.delete(self._bucket, key)
            except Exception:  # the rows are committed; a stray object only costs space
                logger.exception("Could not remove photo %s from %s", key, self._bucket)

    # ------------------------------------------------------------------ try-on (UC17.4)

    async def set_try_on(self, product_id: UUID, enabled: bool, actor: CurrentUser) -> AdminProduct:
        """On needs a category other than ACCESSORY and a reference photo for every colour
        (D4, ADR 0003); off is always allowed. No event: the index does not hold it."""
        async with self._uow_factory() as uow:
            product = await lock_product(uow, product_id)
            if enabled:
                slot = Slot(product.category.slot)
                refusal = _TRY_ON.refusal(slot, colour_order(product.variants), product.images)
                if refusal is not None:
                    raise flat_lay_required(*refusal)
            if product.try_on_enabled != enabled:
                product.try_on_enabled = enabled
                product.updated_at = self._clock()
            audit(actor, "product.try_on", product_id, ["try_on_enabled"])
            await uow.commit()
        return await self.admin_get(product_id)


def flat_lay_required(reason: TryOnRefusal, colours: Sequence[str]) -> AppError:
    return AppError(
        "FLAT_LAY_REQUIRED",
        f"{reason.value}: {', '.join(colours)}",
        extensions={"reason": reason.value, "colors": list(colours)},
    )


def _rejected(exc: ImageRejected) -> AppError:
    if exc.code == "VALIDATION_ERROR":
        return invalid("file", exc.message)
    return AppError(exc.code, exc.message)
