"""SettingsService and DbSettingsProvider (B6 3-4). `update` is the one way a value changes: the
Admin's editor (roadmap C9) and `core-worker set-setting` (plan C10 D2) both use it. Until C9
adds caching, every read asks the database.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core_api.core.errors import AppError
from core_api.core.jobs import EventPublisher
from core_api.core.security import CurrentUser
from core_api.core.settings_provider import SettingsProvider
from core_api.core.uow import UnitOfWork
from core_api.domain.events import SETTINGS_STREAM, SETTINGS_UPDATED
from core_api.domain.settings import InvalidSetting, SettingSchemaRegistry, UnknownSetting
from core_api.models.settings import Setting, SettingHistory
from core_api.repositories.settings import SettingHistoryRepository, SettingRepository
from core_api.schemas.settings import SettingOut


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
    def __init__(
        self,
        provider: SettingsProvider,
        uow_factory: Callable[[], UnitOfWork] | None = None,
        events: EventPublisher | None = None,
        registry: SettingSchemaRegistry | None = None,
    ) -> None:
        """`uow_factory` and `events` are needed by `update` only."""
        self._provider = provider
        self._uow_factory = uow_factory
        self._events = events
        self._registry = registry or SettingSchemaRegistry()

    async def public(self) -> dict[str, Any]:
        return await self._provider.public()

    async def values(self) -> dict[str, Any]:
        """Every setting, for the services that run the shop (B5 4-2)."""
        return await self._provider.all()

    async def update(self, key: str, value: Any, actor: CurrentUser | None) -> SettingOut:
        """Checked by the registry (`UNKNOWN_SETTING`, `INVALID_SETTING_VALUE`), stored with a
        history row (`actor` None: the system), then `settings.updated` after the commit (B5
        6-2). The value it already has writes nothing and sends nothing."""
        assert self._uow_factory is not None and self._events is not None, "update needs both"
        try:
            stored = self._registry.validate(key, value)
        except UnknownSetting as exc:
            raise AppError("UNKNOWN_SETTING", f"No setting {key}") from exc
        except InvalidSetting as exc:
            raise AppError("INVALID_SETTING_VALUE", str(exc)) from exc
        public = self._registry.is_public(key)
        async with self._uow_factory() as uow:
            settings = SettingRepository(uow.session)
            row = await settings.get_locked(key)
            current = self._registry.defaults()[key] if row is None else row.value
            if row is not None and current == stored:
                return SettingOut(key=key, value=current, public=public, changed=False)
            if row is None:  # before the seed: the row is created with the new value
                await settings.add(Setting(key=key, value=stored))
            else:
                row.value = stored
            await SettingHistoryRepository(uow.session).add(
                SettingHistory(
                    setting_key=key, new_value=stored, actor_id=actor.id if actor else None
                )
            )
            events, data = self._events, {"key": key}
            uow.after_commit(lambda: events.publish(SETTINGS_STREAM, SETTINGS_UPDATED, data))
            await uow.commit()
        return SettingOut(key=key, value=stored, public=public, changed=True)
