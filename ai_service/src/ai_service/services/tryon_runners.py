"""TryOnJobRunner and its subclasses (B6 4-2, Template Method), and the sweeper of ai-worker.

`run` is fixed: load the inputs, submit them to the provider, remember its reference. Subclasses
differ only in the inputs. A job that is not PENDING is skipped, so redelivery is harmless.
Failures that may pass (core or storage unreachable) are raised and the message is retried;
failures that will not (photo deleted, product gone, provider refusal) fail the job.
"""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.image_fetcher import ImageFetcher
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.outfit import TOP, VariantInfo
from ai_service.domain.tryon import (
    PROVIDER_ERROR,
    TIMEOUT,
    JobKind,
    JobStatus,
    OutfitComposer,
    ProviderResult,
    ProviderState,
)
from ai_service.models.tryon import TryOnJob
from ai_service.repositories.tryon import TryOnJobRepository, UserPhotoRepository
from ai_service.services.tryon_results import TryOnResults

logger = logging.getLogger(__name__)

JOB_TIMEOUT = timedelta(minutes=10)  # B6 4-2, NFR07


class JobInputsUnavailable(Exception):
    """The job can never run: something it needs is gone."""


@dataclass(frozen=True)
class JobInputs:
    person: bytes  # for a video: the finished try-on image
    garment: bytes = b""


@dataclass(frozen=True)
class RunnerDeps:
    uow_factory: Callable[[], UnitOfWork]
    core: CoreApiClient
    storage: ObjectStorage
    fetcher: ImageFetcher
    provider: TryOnProvider
    results: TryOnResults
    bucket: str
    callback_url: str


class TryOnJobRunner(ABC):
    def __init__(self, deps: RunnerDeps) -> None:
        self._deps = deps

    async def run(self, job_id: UUID) -> None:
        async with self._deps.uow_factory() as uow:
            jobs = TryOnJobRepository(uow.session)
            job = await jobs.get(job_id)
            if job is None or job.status != JobStatus.PENDING:
                return
            variant_ids = (await jobs.items([job_id]))[job_id]
            uow.session.expunge_all()  # keep the row: leaving rolls back and expires it
        try:
            inputs = await self.load_inputs(job, variant_ids)
        except JobInputsUnavailable as exc:
            logger.warning("Job %s cannot run: %s", job_id, exc)
            await self.on_failure(job_id, exc)
            return
        try:
            ref = await self.submit(inputs)
        except Exception as exc:  # recorded on the job: the user sees it and keeps the use
            logger.exception("Provider refused job %s", job_id)
            await self.on_failure(job_id, exc)
            return
        await self._deps.results.mark_processing(job_id, ref)
        if self._deps.provider.synchronous:  # ADR 0041: the picture is already there
            await self.on_result(job_id, await self._deps.provider.fetch_result(ref))

    @abstractmethod
    async def load_inputs(self, job: TryOnJob, variant_ids: list[UUID]) -> JobInputs: ...

    async def submit(self, inputs: JobInputs) -> str:
        return await self._deps.provider.submit_image(
            inputs.person, inputs.garment, self._deps.callback_url
        )

    async def on_result(self, job_id: UUID, result: ProviderResult) -> None:
        await self._deps.results.apply(job_id, result)

    async def on_failure(self, job_id: UUID, error: Exception) -> None:
        await self._deps.results.fail(job_id, PROVIDER_ERROR)

    # ------------------------------------------------------------------ inputs

    async def _photo(self, job: TryOnJob) -> bytes:
        async with self._deps.uow_factory() as uow:
            assert job.photo_id is not None
            photo = await UserPhotoRepository(uow.session).get_live(job.photo_id, job.user_id)
            key = photo.object_key if photo else None
        if key is None:
            raise JobInputsUnavailable("the photo was deleted")
        return await self._stored(key)

    async def _stored(self, key: str) -> bytes:
        try:
            return await self._deps.storage.get(self._deps.bucket, key)
        except AppError as exc:
            raise _permanent(exc) from exc

    async def _variants(self, ids: list[UUID]) -> list[VariantInfo]:
        body = await self._deps.core.internal(
            "/internal/v1/variants", {"ids": ",".join(str(i) for i in ids)}
        )
        infos = [VariantInfo.from_core(item) for item in body["items"]]
        if len(infos) != len(ids) or not all(i.tryon_image_url for i in infos):
            raise JobInputsUnavailable("a product is gone or has no try-on image")
        return infos

    async def _garment(self, url: str) -> bytes:
        try:
            return await self._deps.fetcher.fetch(url)
        except AppError as exc:
            raise _permanent(exc) from exc


def _permanent(exc: AppError) -> Exception:
    """A 4xx will not get better; anything else is retried."""
    return JobInputsUnavailable(str(exc)) if exc.status < 500 else exc


class ImageJobRunner(TryOnJobRunner):
    async def load_inputs(self, job: TryOnJob, variant_ids: list[UUID]) -> JobInputs:
        person = await self._photo(job)
        [info] = await self._variants(variant_ids)
        return JobInputs(person, await self._garment(info.tryon_image_url or ""))


class SetImageJobRunner(TryOnJobRunner):
    def __init__(self, deps: RunnerDeps, composer: OutfitComposer | None = None) -> None:
        super().__init__(deps)
        self._composer = composer or OutfitComposer()

    async def load_inputs(self, job: TryOnJob, variant_ids: list[UUID]) -> JobInputs:
        person = await self._photo(job)
        top, bottom = sorted(await self._variants(variant_ids), key=lambda i: i.slot != TOP)
        # ADR 0003: one photo of a model wearing the whole set is used as it is.
        if top.tryon_image_url == bottom.tryon_image_url:
            return JobInputs(person, await self._garment(top.tryon_image_url or ""))
        pieces = [await self._garment(i.tryon_image_url or "") for i in (top, bottom)]
        return JobInputs(person, await asyncio.to_thread(self._composer.compose, *pieces))


class VideoJobRunner(TryOnJobRunner):
    """UC13: the input is the source job's result picture."""

    async def load_inputs(self, job: TryOnJob, variant_ids: list[UUID]) -> JobInputs:
        async with self._deps.uow_factory() as uow:
            assert job.source_job_id is not None
            source = await TryOnJobRepository(uow.session).get(job.source_job_id)
            usable = source and source.media_deleted_at is None
            key = source.result_key if source and usable else None
        if key is None:
            raise JobInputsUnavailable("the source picture was deleted")
        return JobInputs(await self._stored(key))

    async def submit(self, inputs: JobInputs) -> str:
        return await self._deps.provider.submit_video(inputs.person, self._deps.callback_url)


class TryOnRunners:
    """The runner of each job kind."""

    def __init__(self, runners: dict[JobKind, TryOnJobRunner]) -> None:
        self._runners = runners

    @classmethod
    def build(cls, deps: RunnerDeps) -> TryOnRunners:
        return cls(
            {
                JobKind.IMAGE: ImageJobRunner(deps),
                JobKind.SET_IMAGE: SetImageJobRunner(deps),
                JobKind.VIDEO: VideoJobRunner(deps),
            }
        )

    async def run(self, uow_factory: Callable[[], UnitOfWork], job_id: UUID) -> None:
        async with uow_factory() as uow:
            job: Any = await TryOnJobRepository(uow.session).get(job_id)
            kind = JobKind(job.kind) if job else None
        if kind is None:
            logger.warning("No try-on job %s", job_id)
            return
        await self._runners[kind].run(job_id)


class TryOnSweeper:
    """Periodic job (B6 4-2): fails jobs older than 10 minutes after asking the provider once
    (a lost webhook must not waste a finished result), and polls providers without webhooks."""

    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        provider: TryOnProvider,
        results: TryOnResults,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._provider = provider
        self._results = results
        self._clock = clock

    async def run(self) -> None:
        deadline = self._clock() - JOB_TIMEOUT
        async with self._uow_factory() as uow:
            jobs = TryOnJobRepository(uow.session)
            stale = [(j.id, j.provider_ref) for j in await jobs.find_stale(deadline)]
            waiting = []
            if not self._provider.supports_webhook:
                waiting = [(j.id, j.provider_ref) for j in await jobs.find_processing(deadline)]
        for job_id, ref in waiting:
            if result := await self._ask(ref):
                await self._results.apply(job_id, result)
        for job_id, ref in stale:
            result = await self._ask(ref)
            if result and result.state is not ProviderState.PENDING:
                await self._results.apply(job_id, result)
            else:
                await self._results.fail(job_id, TIMEOUT)

    async def _ask(self, ref: str | None) -> ProviderResult | None:
        if ref is None:
            return None
        try:
            return await self._provider.fetch_result(ref)
        except Exception:
            logger.exception("Cannot fetch try-on result %s", ref)
            return None
