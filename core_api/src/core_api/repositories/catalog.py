"""Catalog repositories (B6 3-2). They never commit."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from core_api.core.repository import Repository
from core_api.models.catalog import Category, Product, SizeChart


class CategoryRepository(Repository[Category]):
    model = Category

    async def ids_by_slug(self) -> dict[str, UUID]:
        rows = await self._session.execute(select(Category.slug, Category.id))
        return dict(rows.all())


class SizeChartRepository(Repository[SizeChart]):
    model = SizeChart

    async def ids_by_name(self) -> dict[str, UUID]:
        rows = await self._session.execute(select(SizeChart.name, SizeChart.id))
        return dict(rows.all())


class ProductRepository(Repository[Product]):
    model = Product

    async def slugs_and_ids(self) -> set[str | UUID]:
        """Every slug and id in use, to tell whether a product exists already."""
        rows = (await self._session.execute(select(Product.slug, Product.id))).all()
        return {value for row in rows for value in row}
