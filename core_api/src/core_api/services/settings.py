"""SettingsService and DbSettingsProvider (B6 3-4). `update` is the one way a value changes: the
Admin's editor (plan C9) and `core-worker set-setting` (plan C10 D2) both use it. Core reads the
database at each use, so a change takes effect at once (plan C9 rule 1).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import func

from core_api.core.errors import AppError, FieldError
from core_api.core.jobs import EventPublisher
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.settings_provider import SettingsProvider
from core_api.core.uow import UnitOfWork
from core_api.domain.events import SETTINGS_STREAM, SETTINGS_UPDATED
from core_api.domain.settings import (
    RETENTION,
    TERMS_VERSION,
    InvalidSetting,
    SettingSchemaRegistry,
    UnknownSetting,
)
from core_api.models.identity import User
from core_api.models.settings import Setting, SettingHistory
from core_api.repositories.settings import SettingHistoryRepository, SettingRepository
from core_api.schemas.settings import (
    SettingActor,
    SettingHistoryOut,
    SettingItem,
    SettingList,
    SettingOut,
)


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

    async def list_all(self) -> SettingList:
        """Every key with its value, default, schema and last change (D21)."""
        defaults = self._registry.defaults()
        async with self._uow_factory_checked() as uow:
            stored = await SettingRepository(uow.session).values()
            latest = await SettingHistoryRepository(uow.session).latest()
            items = []
            for key in self._registry.keys():  # noqa: SIM118 - not a dict
                at, actor = latest.get(key, (None, None))
                items.append(
                    SettingItem(
                        key=key,
                        group=self._registry.group(key),
                        value=stored.get(key, defaults[key]),
                        default=defaults[key],
                        public=self._registry.is_public(key),
                        schema=self._registry.json_schema(key),
                        updated_at=at,
                        updated_by=_actor(actor),
                    )
                )
        return SettingList(items=items)

    async def history(self, key: str, page: int, page_size: int) -> Page[SettingHistoryOut]:
        """Newest first, each row with the value it replaced."""
        if key not in self._registry.defaults():
            raise AppError("UNKNOWN_SETTING", f"No setting {key}")
        async with self._uow_factory_checked() as uow:
            found = await SettingHistoryRepository(uow.session).history_page(key, page, page_size)
            items = [
                SettingHistoryOut(
                    value=row.new_value,
                    previous=before,
                    created_at=row.created_at,
                    actor=_actor(actor),
                )
                for row, before, actor in found.items
            ]
        return Page(items, found.page, found.page_size, found.total)

    async def update(
        self, key: str, value: Any, actor: CurrentUser | None, terms_version: Any = None
    ) -> SettingOut:
        """Checked by the registry (`UNKNOWN_SETTING`, `INVALID_SETTING_VALUE`), stored with a
        history row (`actor` None: the system), then `settings.updated` after the commit (B5
        6-2). A value the key already has writes nothing and sends nothing.

        D20: raising `photo.retention_days` needs a newer `terms_version` in the same call; both
        keys are then written in this unit of work, with a history row and an event each. The
        rows are locked in key order, so changes of one key, and of the two together, take
        turns. `changed` says whether anything was written."""
        assert self._events is not None, "update needs events"
        changes = {key: self._checked(key, value)}
        if terms_version is not None:
            if key != RETENTION:
                raise AppError(
                    "VALIDATION_ERROR",
                    errors=[FieldError("terms_version", f"only goes with {RETENTION}")],
                )
            changes[TERMS_VERSION] = self._checked(TERMS_VERSION, terms_version)
        locked = sorted(set(changes) | ({TERMS_VERSION} if key == RETENTION else set()))
        defaults = self._registry.defaults()
        async with self._uow_factory_checked() as uow:
            settings = SettingRepository(uow.session)
            rows = {k: await settings.get_locked(k) for k in locked}
            current = {k: defaults[k] if rows[k] is None else rows[k].value for k in locked}
            reason = self._registry.cross_check(changes, current)
            if reason is not None:
                raise AppError(
                    "INVALID_SETTING_VALUE",
                    f"Raising {RETENTION} needs a newer {TERMS_VERSION} (terms_version)",
                    extensions={"reason": reason},
                )
            written = []
            for k, stored in changes.items():
                row = rows[k]
                if row is not None and row.value == stored:
                    continue
                if row is None:  # before the seed: the row is created with the new value
                    await settings.add(Setting(key=k, value=stored))
                else:
                    row.value = stored
                await SettingHistoryRepository(uow.session).add(
                    SettingHistory(
                        setting_key=k,
                        new_value=stored,
                        actor_id=actor.id if actor else None,
                        # The time it is written, after the lock: rows of one key keep the
                        # order in which they were applied (the transaction's start may not).
                        created_at=func.clock_timestamp(),
                    )
                )
                written.append(k)
            events = self._events
            for k in written:
                data = {"key": k}
                uow.after_commit(
                    lambda data=data: events.publish(SETTINGS_STREAM, SETTINGS_UPDATED, data)
                )
            await uow.commit()
        public = self._registry.is_public(key)
        return SettingOut(key=key, value=changes[key], public=public, changed=bool(written))

    def _checked(self, key: str, value: Any) -> Any:
        try:
            return self._registry.validate(key, value)
        except UnknownSetting as exc:
            raise AppError("UNKNOWN_SETTING", f"No setting {key}") from exc
        except InvalidSetting as exc:
            raise AppError("INVALID_SETTING_VALUE", str(exc)) from exc

    def _uow_factory_checked(self) -> UnitOfWork:
        assert self._uow_factory is not None, "this method needs uow_factory"
        return self._uow_factory()


def _actor(user: User | None) -> SettingActor | None:
    return None if user is None else SettingActor(id=user.id, full_name=user.full_name)
