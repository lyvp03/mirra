"""SettingsService and DbSettingsProvider (B6 3-4). Changing settings arrives with
administration (roadmap C9), and with it any caching: until then every read asks the database.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core_api.core.settings_provider import SettingsProvider
from core_api.core.uow import UnitOfWork
from core_api.domain.settings import SettingSchemaRegistry
from core_api.repositories.settings import SettingRepository


class DbSettingsProvider(SettingsProvider):
    """The `settings` table; a key without a row has its default (before the seed ran)."""

    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        registry: SettingSchemaRegistry | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._registry = registry or SettingSchemaRegistry()

    async def get(self, key: str) -> Any:
        return (await self.all())[key]

    async def public(self) -> dict[str, Any]:
        values = await self.all()
        return {key: value for key, value in values.items() if self._registry.is_public(key)}

    async def all(self) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            stored = await SettingRepository(uow.session).values()
        return self._registry.defaults() | stored


class SettingsService:
    def __init__(self, provider: SettingsProvider) -> None:
        self._provider = provider

    async def public(self) -> dict[str, Any]:
        return await self._provider.public()

    async def values(self) -> dict[str, Any]:
        """Every setting, for the services that run the shop (B5 4-2)."""
        return await self._provider.all()
