"""Catalog repositories (B6 3-2). They never commit."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Integer, Select, cast, false, func, or_, select
from sqlalchemy.orm import selectinload

from core_api.core.repository import Page, Repository
from core_api.domain.catalog import SKU_PREFIX, ProductFilter, ProductSort, ProductStatus
from core_api.models.catalog import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
    Promotion,
    SizeChart,
)
from core_api.models.orders import InventoryLedger, OrderItem

MAX_SEARCH_WORDS = 10
_WORD = re.compile(r"[^\W_]+")
_SHOWN = (
    selectinload(Product.category),
    selectinload(Product.variants),
    selectinload(Product.images),
)


class CategoryRepository(Repository[Category]):
    model = Category

    async def in_menu_order(self) -> list[Category]:
        query = select(Category).order_by(Category.created_at, Category.slug)
        return list(await self._session.scalars(query))

    async def ids_by_slug(self) -> dict[str, UUID]:
        rows = await self._session.execute(select(Category.slug, Category.id))
        return dict(rows.all())

    async def by_slug(self, slug: str) -> Category | None:
        return await self._session.scalar(select(Category).where(Category.slug == slug))


class SizeChartRepository(Repository[SizeChart]):
    model = SizeChart

    async def ids_by_name(self) -> dict[str, UUID]:
        rows = await self._session.execute(select(SizeChart.name, SizeChart.id))
        return dict(rows.all())

    async def list(self) -> list[SizeChart]:
        """By name (D14)."""
        return list(await self._session.scalars(select(SizeChart).order_by(SizeChart.name)))

    async def get_locked(self, chart_id: UUID) -> SizeChart | None:
        return await self._session.get(
            SizeChart, chart_id, populate_existing=True, with_for_update=True
        )


class ProductRepository(Repository[Product]):
    model = Product

    async def any_exists(self) -> bool:
        return await self._session.scalar(select(Product.id).limit(1)) is not None

    async def ids(self) -> list[UUID]:
        return list(await self._session.scalars(select(Product.id).order_by(Product.id)))

    async def get_with_all(self, product_id: UUID) -> Product | None:
        return await self._session.get(Product, product_id, options=_SHOWN)

    async def get_by_slug(self, slug: str) -> Product | None:
        """With everything its page shows, whatever its status."""
        query = select(Product).where(Product.slug == slug)
        return await self._session.scalar(query.options(*_SHOWN, selectinload(Product.size_chart)))

    async def search(self, f: ProductFilter, page: int, at: datetime) -> Page[Product]:
        """Published products matching `f`; prices are those at `at`."""
        price = _effective_price(at)
        query = select(Product).where(Product.status == ProductStatus.PUBLISHED)
        for condition in (*_product_conditions(f, price), *_word_conditions(f.q)):
            query = query.where(condition)
        return await self.page(_ordered(query, f.sort, price).options(*_SHOWN), page, f.page_size)

    # ------------------------------------------------------------------ staff (plan C8)

    async def admin_search(
        self,
        q: str,
        categories: Sequence[str],
        status: ProductStatus | None,
        priced: bool | None,
        page: int,
        size: int,
    ) -> Page[Product]:
        """Every product, hidden ones too, last changed first (D19). `q` matches the names,
        the slug or a SKU."""
        query = select(Product)
        if q.strip():
            needle = f"%{_escaped(unicodedata.normalize('NFC', q.strip()))}%"
            skus = select(ProductVariant.product_id).where(ProductVariant.sku.ilike(needle))
            query = query.where(
                or_(
                    Product.name.ilike(needle),
                    Product.name_vi.ilike(needle),
                    Product.slug.ilike(needle),
                    Product.id.in_(skus),
                )
            )
        if categories:
            wanted = select(Category.id).where(Category.slug.in_(categories))
            query = query.where(Product.category_id.in_(wanted))
        if status is not None:
            query = query.where(Product.status == status)
        if priced is not None:
            query = query.where(Product.price.is_not(None) if priced else Product.price.is_(None))
        ordered = query.order_by(Product.updated_at.desc(), Product.id).options(*_SHOWN)
        return await self.page(ordered, page, size)

    async def get_for_staff(self, product_id: UUID) -> Product | None:
        """With everything the editor shows (A04)."""
        options = (*_SHOWN, selectinload(Product.size_chart))
        return await self._session.get(Product, product_id, options=options)

    async def get_locked(self, product_id: UUID) -> Product | None:
        """`SELECT ... FOR UPDATE` with its category, size chart, variants and photos: every
        write to a product or its children holds this lock (plan C8 rule 1)."""
        query = (
            select(Product)
            .where(Product.id == product_id)
            .with_for_update(of=Product)
            .execution_options(populate_existing=True)
            .options(*_SHOWN, selectinload(Product.size_chart))
        )
        return await self._session.scalar(query)

    async def has_orders(self, product_id: UUID) -> bool:
        """Order lines of any of its variants."""
        query = (
            select(OrderItem.variant_id)
            .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
            .where(ProductVariant.product_id == product_id)
            .limit(1)
        )
        return await self._session.scalar(query) is not None

    async def has_history(self, product_id: UUID) -> bool:
        """Order lines or stock ledger rows: such a product cannot be deleted (D5)."""
        if await self.has_orders(product_id):
            return True
        query = (
            select(InventoryLedger.id)
            .join(ProductVariant, ProductVariant.id == InventoryLedger.variant_id)
            .where(ProductVariant.product_id == product_id)
            .limit(1)
        )
        return await self._session.scalar(query) is not None

    async def slug_exists(self, slug: str) -> bool:
        found = await self._session.scalar(select(Product.id).where(Product.slug == slug))
        return found is not None

    async def max_sku_number(self) -> int:
        """The highest product number of a generated SKU (`MR###-...`), 0 when there is none."""
        number = func.substring(ProductVariant.sku, f"^{SKU_PREFIX}([0-9]{{1,9}})-")
        return int(await self._session.scalar(select(func.max(cast(number, Integer)))) or 0)


class VariantRepository(Repository[ProductVariant]):
    model = ProductVariant

    async def has_history(self, ids: Sequence[UUID]) -> set[UUID]:
        """The variants among `ids` with order lines or stock ledger rows."""
        if not ids:
            return set()
        ordered = select(OrderItem.variant_id).where(OrderItem.variant_id.in_(ids))
        moved = select(InventoryLedger.variant_id).where(InventoryLedger.variant_id.in_(ids))
        return set(await self._session.scalars(ordered.union(moved)))

    async def sku_exists(self, sku: str) -> bool:
        query = select(ProductVariant.id).where(ProductVariant.sku == sku)
        return await self._session.scalar(query) is not None

    async def get_many(self, ids: Sequence[UUID]) -> list[tuple[ProductVariant, Product]]:
        """Each variant found, with its product, its category, its photos and its sibling
        variants (the thumbnail rule needs the colour order)."""
        query = (
            select(ProductVariant, Product)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(ProductVariant.id.in_(ids))
            .options(
                selectinload(Product.category),
                selectinload(Product.images),
                selectinload(Product.variants),
            )
        )
        return [(row[0], row[1]) for row in await self._session.execute(query)]

    async def lock_many(self, ids: Sequence[UUID]) -> list[tuple[ProductVariant, Product]]:
        """The variants `SELECT ... FOR UPDATE`, in id order so two orders never deadlock, each
        with its product, photos and sibling variants (B6 7-2: Ordering's one use of Catalog).
        Only the variant rows are locked; `StockPolicy` changes their `stock`."""
        locked = (
            select(ProductVariant)
            .where(ProductVariant.id.in_(ids))
            .order_by(ProductVariant.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        variants = list(await self._session.scalars(locked))
        products = await self._session.scalars(
            select(Product)
            .where(Product.id.in_({v.product_id for v in variants}))
            .options(selectinload(Product.images), selectinload(Product.variants))
        )
        by_id = {p.id: p for p in products}
        return [(variant, by_id[variant.product_id]) for variant in variants]

    async def stock_rows(
        self,
        *,
        low_only: bool,
        threshold: int,
        q: str,
        category: str | None,
        page: int,
        size: int,
    ) -> tuple[list[tuple[ProductVariant, Product]], int]:
        """UC19.1: every variant with its product, lowest stock first then by SKU; `low_only`
        keeps those at or below the threshold; `q` matches the SKU or the product's names;
        `category` is a slug."""
        query = select(ProductVariant, Product).join(
            Product, Product.id == ProductVariant.product_id
        )
        if category:
            wanted = select(Category.id).where(Category.slug == category)
            query = query.where(Product.category_id.in_(wanted))
        if low_only:
            query = query.where(ProductVariant.stock <= threshold)
        if q.strip():
            needle = f"%{q.strip()}%"
            query = query.where(
                or_(
                    ProductVariant.sku.ilike(needle),
                    Product.name.ilike(needle),
                    Product.name_vi.ilike(needle),
                )
            )
        total = await self._session.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self._session.execute(
            query.order_by(ProductVariant.stock, ProductVariant.sku)
            .offset((page - 1) * size)
            .limit(size)
        )
        return [(row[0], row[1]) for row in rows], int(total or 0)

    async def get_locked(self, variant_id: UUID) -> tuple[ProductVariant, Product] | None:
        """One variant `FOR UPDATE` with its product (UC19.2)."""
        found = await self.lock_many([variant_id])
        return found[0] if found else None

    async def base_prices(self, ids: Sequence[UUID]) -> list[tuple[UUID, UUID, int]]:
        """(variant, product, price before promotions) of the variants that have a price."""
        query = (
            select(ProductVariant.id, Product.id, Product.price)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(ProductVariant.id.in_(ids), Product.price.is_not(None))
        )
        return [tuple(row) for row in await self._session.execute(query)]


class ImageRepository(Repository[ProductImage]):
    model = ProductImage

    async def key_in_use(self, key: str, except_ids: Sequence[UUID] = ()) -> bool:
        """Another row shows this object: seeded set photos share keys (plan C8 rule 6)."""
        query = select(ProductImage.id).where(ProductImage.object_key == key)
        if except_ids:
            query = query.where(ProductImage.id.not_in(except_ids))
        return await self._session.scalar(query.limit(1)) is not None


class PromotionRepository(Repository[Promotion]):
    model = Promotion

    async def active_for(self, product_ids: Sequence[UUID], at: datetime) -> list[Promotion]:
        query = select(Promotion).where(Promotion.product_id.in_(product_ids), *_active(at))
        return list(await self._session.scalars(query))

    async def list_for(self, product_id: UUID) -> list[Promotion]:
        """Newest first: the latest start leads."""
        query = (
            select(Promotion)
            .where(Promotion.product_id == product_id)
            .order_by(Promotion.starts_at.desc(), Promotion.created_at.desc(), Promotion.id)
        )
        return list(await self._session.scalars(query))

    async def find_overlapping(
        self,
        product_id: UUID,
        start: datetime,
        end: datetime,
        except_id: UUID | None = None,
    ) -> list[Promotion]:
        """Promotions of the product sharing a moment with `[start, end)`; touching ones do
        not. The caller holds the product's lock, so two inserts cannot both pass."""
        query = select(Promotion).where(
            Promotion.product_id == product_id,
            Promotion.starts_at < end,
            Promotion.ends_at > start,
        )
        if except_id is not None:
            query = query.where(Promotion.id != except_id)
        return list(await self._session.scalars(query.order_by(Promotion.starts_at, Promotion.id)))


def _escaped(text: str) -> str:
    """`%` and `_` typed by the user are matched as themselves."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _active(at: datetime) -> tuple[ColumnElement[bool], ...]:
    return Promotion.starts_at <= at, Promotion.ends_at > at


def _effective_price(at: datetime) -> ColumnElement[int]:
    """PriceCalculator.effective_price in SQL, to filter and sort by it (plan C2 rule 2)."""
    lowest = (
        select(func.min(Promotion.sale_price))
        .where(Promotion.product_id == Product.id, *_active(at))
        .correlate(Product)
        .scalar_subquery()
    )
    return func.least(Product.price, func.coalesce(lowest, Product.price))


def _product_conditions(f: ProductFilter, price: ColumnElement[int]) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if f.categories:
        wanted = select(Category.id).where(Category.slug.in_(f.categories))
        conditions.append(Product.category_id.in_(wanted))
    if f.color is not None or f.size is not None or f.in_stock:
        conditions.append(_one_variant(f))
    if f.price_min is not None:
        conditions.append(price >= f.price_min)
    if f.price_max is not None:
        conditions.append(price <= f.price_max)
    if f.on_sale:
        conditions.append(price < Product.price)
    if f.try_on:
        conditions.append(Product.try_on_enabled)
    if f.ids is not None:
        conditions.append(Product.id.in_(f.ids))
    return conditions


def _one_variant(f: ProductFilter) -> ColumnElement[bool]:
    """Colour, size and stock must hold for the same variant."""
    query = select(ProductVariant.id).where(ProductVariant.product_id == Product.id)
    if f.color is not None:
        query = query.where(func.lower(ProductVariant.color) == func.lower(f.color))
    if f.size is not None:
        query = query.where(func.lower(ProductVariant.size) == func.lower(f.size))
    if f.in_stock:
        query = query.where(ProductVariant.stock > 0)
    return query.correlate(Product).exists()


def _word_conditions(q: str) -> list[ColumnElement[bool]]:
    """Every word starts a word of the names or the description, accents ignored (UC05; plan C2
    rule 3). A search without a letter or digit finds nothing; a blank one is no search.
    Only letters and digits reach the query, each as a quoted lexeme."""
    if not q.strip():
        return []
    found = _WORD.findall(unicodedata.normalize("NFC", q).lower())
    words = list(dict.fromkeys(found))[:MAX_SEARCH_WORDS]
    if not words:
        return [false()]
    named = func.concat_ws(" ", Product.name, Product.name_vi, Product.description)
    # Punctuation becomes spaces: the parser would keep "cotton/spandex" as one word.
    spaced = func.regexp_replace(named, "[[:punct:]]+", " ", "g")
    lexemes = [func.quote_literal(func.core.unaccent(word)).concat(":*") for word in words]
    # One vector and one query per row, however many words were typed.
    wanted = func.to_tsquery("simple", func.concat_ws(" & ", *lexemes))
    return [func.to_tsvector("simple", func.core.unaccent(spaced)).op("@@")(wanted)]


def _ordered(
    query: Select[tuple[Product]], sort: ProductSort, price: ColumnElement[int]
) -> Select[tuple[Product]]:
    first = {
        ProductSort.CHEAPEST: price.asc(),
        ProductSort.DEAREST: price.desc(),
        ProductSort.NEWEST: Product.created_at.desc(),
    }[sort]
    return query.order_by(first, Product.id)
