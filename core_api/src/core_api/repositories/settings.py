"""SettingRepository and SettingHistoryRepository (B6 3-4). They never commit."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on

from core_api.core.repository import Page, Repository
from core_api.models.identity import User
from core_api.models.settings import Setting, SettingHistory


class SettingRepository(Repository[Setting]):
    model = Setting

    async def values(self) -> dict[str, Any]:
        rows = await self._session.execute(select(Setting.key, Setting.value))
        return dict(rows.all())

    async def get_locked(self, key: str) -> Setting | None:
        """`SELECT ... FOR UPDATE`: two changes of one key wait for each other."""
        query = (
            select(Setting)
            .where(Setting.key == key)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await self._session.scalar(query)


class SettingHistoryRepository(Repository[SettingHistory]):
    model = SettingHistory

    async def latest(self) -> dict[str, tuple[datetime, User | None]]:
        """key -> when its newest history row was written, and by whom (None: the system)."""
        query = (
            select(SettingHistory.setting_key, SettingHistory.created_at, User)
            .outerjoin(User, User.id == SettingHistory.actor_id)
            .order_by(
                SettingHistory.setting_key,
                SettingHistory.created_at.desc(),
                SettingHistory.id.desc(),
            )
            .ext(distinct_on(SettingHistory.setting_key))
        )
        rows = await self._session.execute(query)
        return {key: (at, actor) for key, at, actor in rows}

    async def history_page(
        self, key: str, page: int, size: int
    ) -> Page[tuple[SettingHistory, Any, User | None]]:
        """A key's rows newest first, each with the value before it (B4: the old value is the
        row before) and its actor."""
        previous = (
            func.lag(SettingHistory.new_value)
            .over(
                partition_by=SettingHistory.setting_key,
                order_by=(SettingHistory.created_at, SettingHistory.id),
            )
            .label("previous")
        )
        ordered = (
            select(SettingHistory.id, previous).where(SettingHistory.setting_key == key).subquery()
        )
        query = (
            select(SettingHistory, ordered.c.previous, User)
            .join(ordered, ordered.c.id == SettingHistory.id)
            .outerjoin(User, User.id == SettingHistory.actor_id)
        )
        total = await self._session.scalar(
            select(func.count()).where(SettingHistory.setting_key == key)
        )
        rows = await self._session.execute(
            query.order_by(SettingHistory.created_at.desc(), SettingHistory.id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        items = [(row, before, actor) for row, before, actor in rows]
        return Page(items, page, size, int(total or 0))
