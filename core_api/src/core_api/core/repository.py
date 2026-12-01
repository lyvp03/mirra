"""Repository[T] and Page (B6 2): queries and writes of one aggregate. A repository never
commits; the unit of work does."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_PAGE_SIZE = 100  # B5 1-3


@dataclass(frozen=True)
class Page[T]:
    """The B5 1-3 list answer."""

    items: list[T]
    page: int
    page_size: int
    total: int


class Repository[T]:
    model: type[T]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: UUID) -> T | None:
        return await self._session.get(self.model, id)

    async def add(self, entity: T) -> None:
        """Insert now, so server defaults and constraint errors appear here."""
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)

    async def delete(self, entity: T) -> None:
        await self._session.delete(entity)
        await self._session.flush()

    async def page(self, query: Select[Any], page: int, size: int) -> Page[T]:
        """One page of `query`, which selects the model and carries a total ordering."""
        if page < 1 or not 1 <= size <= MAX_PAGE_SIZE:
            raise ValueError(f"page {page} and size {size} must be checked by the route")
        counted = select(func.count()).select_from(query.order_by(None).subquery())
        total = await self._session.scalar(counted)
        rows = await self._session.scalars(query.offset((page - 1) * size).limit(size))
        return Page(list(rows), page, size, int(total or 0))
