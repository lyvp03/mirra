"""FaqRepository (B6 3-2). It never commits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from core_api.core.repository import Repository
from core_api.models.faqs import Faq


class FaqRepository(Repository[Faq]):
    model = Faq

    async def list(self, kind: str | None = None, *, active_only: bool = False) -> list[Faq]:
        """Policies and questions, each kind in the order of its questions."""
        query = select(Faq).order_by(Faq.kind, Faq.question, Faq.id)
        if kind is not None:
            query = query.where(Faq.kind == kind)
        if active_only:
            query = query.where(Faq.active)
        return [faq for faq in await self._session.scalars(query)]

    async def ids(self) -> list[UUID]:
        return [i for i in await self._session.scalars(select(Faq.id).order_by(Faq.id))]

    async def any_exists(self) -> bool:
        return await self._session.scalar(select(Faq.id).limit(1)) is not None
