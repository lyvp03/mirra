"""SettingRepository and SettingHistoryRepository (B6 3-4). They never commit."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from core_api.core.repository import Repository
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
