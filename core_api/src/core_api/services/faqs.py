"""FaqService (B6 3-2; UC21). Every change is announced after the commit, so the assistant's
search follows it (B5 6-2)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from core_api.core.errors import AppError
from core_api.core.jobs import EventPublisher
from core_api.core.uow import UnitOfWork
from core_api.domain.events import CATALOG_STREAM, FAQ_CHANGED, Change, FaqKind
from core_api.models.faqs import Faq
from core_api.repositories.faqs import FaqRepository
from core_api.schemas.faqs import FaqCmd, FaqOut, FaqPatch, PublicFaq


class FaqService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        events: EventPublisher,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._events = events
        self._clock = clock

    async def list(self, kind: FaqKind | None = None) -> list[FaqOut]:
        """Everything, hidden entries included (staff)."""
        async with self._uow_factory() as uow:
            return [_out(faq) for faq in await FaqRepository(uow.session).list(kind)]

    async def list_public(self, kind: FaqKind | None = None) -> list[PublicFaq]:
        async with self._uow_factory() as uow:
            found = await FaqRepository(uow.session).list(kind, active_only=True)
            return [PublicFaq(**_out(faq).model_dump(exclude={"active"})) for faq in found]

    async def create(self, cmd: FaqCmd) -> FaqOut:
        async with self._uow_factory() as uow:
            faq = Faq(**cmd.model_dump(), updated_at=self._clock())
            await FaqRepository(uow.session).add(faq)
            out = _out(faq)
            self._announce(uow, faq.id, Change.CREATED)
            await uow.commit()
        return out

    async def update(self, id: UUID, cmd: FaqPatch) -> FaqOut:
        async with self._uow_factory() as uow:
            faq = await self._found(uow, id)
            for name, value in cmd.model_dump(exclude_unset=True).items():
                setattr(faq, name, value)
            faq.updated_at = self._clock()
            out = _out(faq)
            self._announce(uow, faq.id, Change.UPDATED)  # switching off is an update too
            await uow.commit()
        return out

    async def delete(self, id: UUID) -> None:
        async with self._uow_factory() as uow:
            await FaqRepository(uow.session).delete(await self._found(uow, id))
            self._announce(uow, id, Change.DELETED)
            await uow.commit()

    async def _found(self, uow: UnitOfWork, id: UUID) -> Faq:
        faq = await FaqRepository(uow.session).get(id)
        if faq is None:
            raise AppError("NOT_FOUND", "No such entry")
        return faq

    def _announce(self, uow: UnitOfWork, id: UUID, change: Change) -> None:
        data = {"faq_id": str(id), "change": change.value}
        uow.after_commit(lambda: self._events.publish(CATALOG_STREAM, FAQ_CHANGED, data))


def _out(faq: Faq) -> FaqOut:
    return FaqOut(
        id=faq.id,
        kind=faq.kind,
        question=faq.question,
        answer=faq.answer,
        active=faq.active,
        updated_at=faq.updated_at,
    )
