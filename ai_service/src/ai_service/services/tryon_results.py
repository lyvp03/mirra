"""The only place a try-on job changes state after it was created (B6 4-2, 5-4).

Webhook, runner and sweeper all finish jobs here. Each change locks the job row and does nothing
unless the job is still open, so a result that arrives twice, or after a timeout, is ignored.
Subscribers are told after the commit (B5 6-3).
"""

from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from PIL import Image, UnidentifiedImageError

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.core.cost import CostRecorder, CostRef, Feature
from ai_service.core.jobs import Notifier
from ai_service.core.uow import UnitOfWork
from ai_service.domain.tryon import (
    INVALID_RESULT,
    OPEN_STATUSES,
    PROVIDER_ERROR,
    JobKind,
    JobStatus,
    ProviderResult,
    ProviderState,
)
from ai_service.models.tryon import TryOnJob
from ai_service.repositories.tryon import TryOnJobRepository, UserPhotoRepository

logger = logging.getLogger(__name__)

JOB_CHANNEL = "mirra:job:{}"
VIDEO_TYPE = ("video/mp4", "mp4")
_IMAGE_TYPES = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


def media_type(kind: str, data: bytes | None) -> tuple[str, str] | None:
    """(content type, extension) of a usable result file, else None."""
    if not data:
        return None
    if kind == JobKind.VIDEO:
        return VIDEO_TYPE if data[4:8] == b"ftyp" else None  # an MP4 container
    try:
        with Image.open(io.BytesIO(data)) as opened:
            opened.verify()
            return _IMAGE_TYPES.get(opened.format or "")
    except (UnidentifiedImageError, OSError, SyntaxError):
        return None


class TryOnResults:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: ObjectStorage,
        notifier: Notifier,
        costs: CostRecorder,
        *,
        bucket: str,
        provider_id: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._notifier = notifier
        self._costs = costs
        self._bucket = bucket
        self._provider_id = provider_id
        self._clock = clock

    async def mark_processing(self, job_id: UUID, ref: str) -> None:
        async with self._uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).get_for_update(job_id)
            if job is None or job.status != JobStatus.PENDING:
                return
            job.status, job.provider_ref = JobStatus.PROCESSING, ref
            await uow.commit()
        await self._notify(job_id, JobStatus.PROCESSING)

    async def apply(self, job_id: UUID, result: ProviderResult) -> None:
        """Record what the provider reported; a pending report changes nothing."""
        if result.state is ProviderState.PENDING:
            return
        if result.state is ProviderState.FAILED:
            logger.warning("Provider failed job %s: %s", job_id, result.error)
            await self.fail(job_id, PROVIDER_ERROR)
            return
        await self._complete(job_id, result.media)

    async def fail(self, job_id: UUID, error: str) -> None:
        async with self._uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).get_for_update(job_id)
            if job is None or job.status not in OPEN_STATUSES:
                return
            job.status, job.error = JobStatus.FAILED, error
            job.completed_at = self._clock()
            await uow.commit()
        await self._notify(job_id, JobStatus.FAILED, error)

    async def _complete(self, job_id: UUID, media: bytes | None) -> None:
        async with self._uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).get_for_update(job_id)
            if job is None or job.status not in OPEN_STATUSES:
                return
            kind = job.kind
            found = await asyncio.to_thread(media_type, kind, media)
            if found is None:
                job.status, job.error = JobStatus.FAILED, INVALID_RESULT
                status = JobStatus.FAILED
            else:
                await self._store(uow, job, media, found)
                job.status = status = JobStatus.COMPLETED
            job.completed_at = self._clock()
            error = job.error
            await uow.commit()
        if status == JobStatus.COMPLETED:  # the provider charges for a result
            video = kind == JobKind.VIDEO
            feature = Feature.TRYON_VIDEO if video else Feature.TRYON_IMAGE
            await self._costs.record_units(
                feature, self._provider_id, 1, CostRef(tryon_job_id=job_id)
            )
        await self._notify(job_id, status, error)

    async def _store(
        self, uow: UnitOfWork, job: TryOnJob, media: bytes, found: tuple[str, str]
    ) -> None:
        if job.photo_id is not None:
            photos = UserPhotoRepository(uow.session)
            if await photos.get_live(job.photo_id, job.user_id) is None:
                job.media_deleted_at = self._clock()  # deleted meanwhile (plan 2.7)
                return
        if job.source_job_id is not None:
            source = await TryOnJobRepository(uow.session).get(job.source_job_id)
            if source is None or source.media_deleted_at is not None:
                job.media_deleted_at = self._clock()  # its picture was deleted meanwhile
                return
        content_type, extension = found
        key = f"results/{job.user_id}/{job.id}.{extension}"
        await self._storage.put(self._bucket, key, media, content_type)
        job.result_key = key

    async def _notify(self, job_id: UUID, status: str, error: str | None = None) -> None:
        data = {"status": str(status), **({"error_code": error} if error else {})}
        await self._notifier.notify(JOB_CHANNEL.format(job_id), data)
