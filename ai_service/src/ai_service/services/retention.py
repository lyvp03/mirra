"""RetentionService (B6 4-2, UC30): delete customer photos and result files older than
`photo.retention_days` (NFR09). Rows stay for statistics; only the files go (B4 8-2)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.core.settings_provider import SettingsProvider
from ai_service.core.uow import UnitOfWork
from ai_service.repositories.tryon import TryOnJobRepository, UserPhotoRepository

logger = logging.getLogger(__name__)

RETENTION_SETTING = "photo.retention_days"
DEFAULT_RETENTION_DAYS = 30


class RetentionService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: ObjectStorage,
        settings: SettingsProvider,
        *,
        bucket: str,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._settings = settings
        self._bucket = bucket

    async def purge_expired(self, now: datetime | None = None) -> int:
        """Returns how many files were removed. One file that cannot be deleted is logged and
        tried again the next day; it does not keep the others alive."""
        now = now or datetime.now(UTC)
        days = await self._settings.get(RETENTION_SETTING, DEFAULT_RETENTION_DAYS)
        before = now - timedelta(days=days)
        async with self._uow_factory() as uow:
            photos = [p.id for p in await UserPhotoRepository(uow.session).find_expired(before)]
            jobs = [j.id for j in await TryOnJobRepository(uow.session).find_expired_media(before)]
        removed = await self._each(photos, self._purge_photo, now)
        removed += await self._each(jobs, self._purge_result, now)
        logger.info("Retention: %d files older than %d days removed", removed, days)
        return removed

    async def _each(
        self,
        ids: list[UUID],
        purge: Callable[[UUID, datetime], Awaitable[None]],
        now: datetime,
    ) -> int:
        removed = 0
        for id in ids:
            try:
                await purge(id, now)
                removed += 1
            except Exception:
                logger.exception("Retention could not delete the file of %s", id)
        return removed

    async def _purge_photo(self, id: UUID, now: datetime) -> None:
        async with self._uow_factory() as uow:
            photo = await UserPhotoRepository(uow.session).get(id)
            if photo is None or photo.deleted_at is not None:
                return
            await self._storage.delete(self._bucket, photo.object_key)
            photo.deleted_at = now
            await uow.commit()

    async def _purge_result(self, id: UUID, now: datetime) -> None:
        async with self._uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).get_for_update(id)
            if job is None or job.media_deleted_at is not None or job.result_key is None:
                return
            await self._storage.delete(self._bucket, job.result_key)
            job.media_deleted_at = now
            await uow.commit()
