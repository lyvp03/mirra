"""WebcamSessionRepository (B6 4-3). It never commits."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.domain.webcam import SessionStatus
from ai_service.models.webcam import WebcamSession


class WebcamSessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, session: WebcamSession) -> WebcamSession:
        self._session.add(session)
        await self._session.flush()
        await self._session.refresh(session)
        return session

    async def get(self, id: UUID) -> WebcamSession | None:
        return await self._session.get(WebcamSession, id)

    async def get_for_update(self, id: UUID) -> WebcamSession | None:
        """Locks the row: the browser's end and the sweeper cannot both charge it."""
        return await self._session.scalar(
            select(WebcamSession)
            .where(WebcamSession.id == id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def targets(self, ids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        """Variants tried on in each session."""
        rows = await self._session.execute(
            select(WebcamSession.id, WebcamSession.target).where(WebcamSession.id.in_(ids))
        )
        return {id: [UUID(v) for v in target["variant_ids"]] for id, target in rows}

    async def count_today(self, user_id: UUID, day_start: datetime) -> int:
        """Sessions started today that used it: still open, or closed with seconds (plan 2.1)."""
        count = await self._session.scalar(
            select(func.count())
            .select_from(WebcamSession)
            .where(
                WebcamSession.user_id == user_id,
                WebcamSession.started_at >= day_start,
                or_(WebcamSession.used_seconds.is_(None), WebcamSession.used_seconds > 0),
            )
        )
        return int(count or 0)

    async def sum_used(self) -> int:
        total = await self._session.scalar(select(func.sum(WebcamSession.used_seconds)))
        return int(total or 0)

    async def sum_used_between(self, first: datetime, after: datetime) -> int:
        """Seconds used by sessions started in [first, after) (UC26)."""
        total = await self._session.scalar(
            select(func.sum(WebcamSession.used_seconds)).where(
                WebcamSession.started_at >= first, WebcamSession.started_at < after
            )
        )
        return int(total or 0)

    async def sum_open_reserved(self) -> int:
        total = await self._session.scalar(
            select(func.sum(WebcamSession.max_seconds)).where(
                WebcamSession.status == SessionStatus.OPEN
            )
        )
        return int(total or 0)

    async def find_open_before(self, before: datetime) -> list[WebcamSession]:
        result = await self._session.scalars(
            select(WebcamSession).where(
                WebcamSession.status == SessionStatus.OPEN, WebcamSession.started_at < before
            )
        )
        return list(result)
