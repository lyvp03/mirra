"""TryOnService (B6 4-2): consent (UC12.1), saved photos (UC12.2, UC14.2), try-on jobs
(UC12, UC32), their progress and history (UC14.1).

Job states change only in `TryOnResults`. Without a provider, core and queue (`jobs=None`)
the job methods answer FEATURE_DISABLED; consent and photos still work.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.image_moderation import ImageModerator, ModerationUnavailable
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.cost import CostGuard, Feature
from ai_service.core.errors import AppError
from ai_service.core.jobs import IDEMPOTENCY_TTL_SECONDS, IdempotencyStore, JobQueue, Notifier
from ai_service.core.security import CurrentUser
from ai_service.core.settings_provider import SettingsProvider
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import next_local_midnight, usage_window_start
from ai_service.domain.images import (
    EXTENSIONS,
    INVALID_PERSON_PHOTO,
    PHOTO_CHECK_UNAVAILABLE,
    SENSITIVE_PHOTO,
    ImageRejected,
    ImageValidator,
)
from ai_service.domain.outfit import SetRule, SetRuleViolation, VariantInfo
from ai_service.domain.roles import Role
from ai_service.domain.tryon import (
    IMAGE_KINDS,
    JobKind,
    JobStatus,
    QuotaExceeded,
    QuotaLimits,
    TryOnQuotaPolicy,
)
from ai_service.models.tryon import TryOnJob, UserPhoto
from ai_service.repositories.tryon import (
    PhotoConsentRepository,
    TryOnJobRepository,
    UserPhotoRepository,
)
from ai_service.repositories.webcam import WebcamSessionRepository
from ai_service.schemas.tryon import (
    ConsentOut,
    CreateJobCmd,
    JobEvent,
    JobItemOut,
    JobResult,
    PhotoOut,
    QuotaOut,
    TryOnHistoryPage,
    TryOnJobOut,
)
from ai_service.services.tryon_results import JOB_CHANNEL, TryOnResults

logger = logging.getLogger(__name__)

MAX_PHOTOS = 3  # UC14.2
SIGNED_URL_TTL = 900  # plan 2.5
DEFAULT_TERMS_VERSION = "2026-12"
DEFAULT_IMAGE_QUOTA, DEFAULT_VIDEO_QUOTA = 5, 2  # B5 7-2
JOB_STREAM = "mirra:jobs:tryon"
STREAM_LIMIT = timedelta(minutes=11)  # a job times out after 10 (plan 2.5)
HISTORY_PAGE_SIZE = 20


@dataclass(frozen=True)
class TryOnConfig:
    bucket: str = "tryon"
    url_ttl: int = SIGNED_URL_TTL


@dataclass(frozen=True)
class TryOnJobDeps:
    """What jobs need on top of consent and photos."""

    core: CoreApiClient
    provider: TryOnProvider
    queue: JobQueue
    notifier: Notifier
    idempotency: IdempotencyStore
    guard: CostGuard
    results: TryOnResults


def user_lock_key(user_id: UUID) -> int:
    """Advisory lock per user: two uploads cannot both pass the photo limit."""
    digest = hashlib.blake2b(f"tryon-user:{user_id}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


class TryOnService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        storage: ObjectStorage,
        validator: ImageValidator,
        settings: SettingsProvider,
        config: TryOnConfig | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        jobs: TryOnJobDeps | None = None,
        *,
        moderator: ImageModerator,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._validator = validator
        self._settings = settings
        self._config = config or TryOnConfig()
        self._clock = clock
        self._jobs = jobs
        self._moderator = moderator
        self._quota = TryOnQuotaPolicy()
        self._set_rule = SetRule()

    # ------------------------------------------------------------------ rules

    async def _require_user(self, user: CurrentUser) -> None:
        """Verified customers only (B5 2-6, BR19), and the feature switched on."""
        if user.role is not Role.CUSTOMER:
            raise AppError("FORBIDDEN", "Try-on is for customers")
        if not user.email_verified:
            raise AppError("EMAIL_NOT_VERIFIED", "Verify your e-mail first")
        if not await self._settings.get("tryon.enabled", True):
            raise AppError("FEATURE_DISABLED", "Try-on is switched off")

    async def _terms_version(self) -> str:
        return str(await self._settings.get("tryon.terms_version", DEFAULT_TERMS_VERSION))

    async def _require_consent(self, uow: UnitOfWork, user: CurrentUser) -> None:
        version = await self._terms_version()
        if await PhotoConsentRepository(uow.session).get(user.id, version) is None:
            raise AppError("CONSENT_REQUIRED", f"Accept photo terms {version} first")

    # ------------------------------------------------------------------ consent (UC12.1)

    async def consent_status(self, user: CurrentUser) -> ConsentOut:
        await self._require_user(user)
        version = await self._terms_version()
        async with self._uow_factory() as uow:
            consent = await PhotoConsentRepository(uow.session).get(user.id, version)
            accepted_at = consent.accepted_at if consent else None
        return ConsentOut(
            terms_version=version, accepted=accepted_at is not None, accepted_at=accepted_at
        )

    async def accept_consent(self, user: CurrentUser, version: str) -> None:
        await self._require_user(user)
        current = await self._terms_version()
        if version != current:
            raise AppError("VALIDATION_ERROR", f"The current terms version is {current}")
        async with self._uow_factory() as uow:
            await PhotoConsentRepository(uow.session).add(user.id, version)
            await uow.commit()

    # ------------------------------------------------------------------ photos

    async def upload_photo(self, user: CurrentUser, data: bytes) -> PhotoOut:
        await self._require_user(user)
        async with self._uow_factory() as uow:
            await self._require_consent(uow, user)
        clean, content_type = await asyncio.to_thread(self._prepare, data)
        await self._moderate(clean)  # last: only a photo that passed leaves the service
        photo_id = uuid4()
        key = f"photos/{user.id}/{photo_id}.{EXTENSIONS[content_type]}"
        async with self._uow_factory() as uow:
            await uow.advisory_lock(user_lock_key(user.id))
            photos = UserPhotoRepository(uow.session)
            if len(await photos.list_live(user.id)) >= MAX_PHOTOS:
                raise AppError("PHOTO_LIMIT_REACHED", f"At most {MAX_PHOTOS} saved photos")
            await self._storage.put(self._config.bucket, key, clean, content_type)
            try:
                photo = await photos.add(
                    UserPhoto(
                        id=photo_id,
                        user_id=user.id,
                        object_key=key,
                        sha256=hashlib.sha256(clean).hexdigest(),
                    )
                )
                created_at = photo.created_at
                await uow.commit()
            except Exception:
                await self._storage.delete(self._config.bucket, key)  # no orphan file
                raise
        return await self._photo_out(photo_id, key, created_at)

    def _prepare(self, data: bytes) -> tuple[bytes, str]:
        """CPU work, run in a thread: type check, metadata removal, person check."""
        try:
            content_type = self._validator.content_type(data)
            clean = self._validator.strip_metadata(data)
            self._validator.validate_person(clean)
        except ImageRejected as exc:
            raise AppError(exc.code, exc.detail) from exc
        return clean, content_type

    async def _moderate(self, photo: bytes) -> None:
        """UC12.2: refuse a sensitive photo, and any photo that cannot be judged (ADR 0014)."""
        smaller = await asyncio.to_thread(self._validator.for_model, photo)
        try:
            found = await self._moderator.sensitive_categories(smaller)
        except ModerationUnavailable as exc:
            logger.warning("Photo moderation unavailable: %s", exc)
            raise AppError("FEATURE_DISABLED", PHOTO_CHECK_UNAVAILABLE) from exc
        if found:
            raise AppError(INVALID_PERSON_PHOTO, SENSITIVE_PHOTO)

    async def list_photos(self, user: CurrentUser) -> list[PhotoOut]:
        await self._require_user(user)
        async with self._uow_factory() as uow:
            rows = [
                (p.id, p.object_key, p.created_at)
                for p in await UserPhotoRepository(uow.session).list_live(user.id)
            ]
        return [await self._photo_out(*row) for row in rows]

    async def delete_photo(self, user: CurrentUser, id: UUID) -> None:
        """The photo and every result made from it (UC14.2). Files first, then the marks: a
        failure leaves the rows, so deleting can be retried."""
        await self._require_user(user)
        async with self._uow_factory() as uow:
            photo = await UserPhotoRepository(uow.session).get_live(id, user.id)
            if photo is None:
                raise AppError("NOT_FOUND", "Photo not found")
            for job in await TryOnJobRepository(uow.session).results_from_photo(id):
                if job.result_key and job.media_deleted_at is None:
                    await self._storage.delete(self._config.bucket, job.result_key)
                    job.media_deleted_at = self._clock()
            await self._storage.delete(self._config.bucket, photo.object_key)
            photo.deleted_at = self._clock()
            await uow.commit()

    async def _photo_out(self, id: UUID, key: str, created_at: datetime) -> PhotoOut:
        url = await self._storage.signed_url(self._config.bucket, key, self._config.url_ttl)
        return PhotoOut(id=id, url=url, created_at=created_at)

    # ------------------------------------------------------------------ jobs (UC12, UC32)

    def _job_deps(self) -> TryOnJobDeps:
        if self._jobs is None:
            raise AppError("FEATURE_DISABLED", "No try-on provider is configured")
        return self._jobs

    async def _limits(self) -> QuotaLimits:
        get = self._settings.get
        return QuotaLimits(
            image=await get("tryon.daily_image_quota", DEFAULT_IMAGE_QUOTA),
            video=await get("tryon.daily_video_quota", DEFAULT_VIDEO_QUOTA),
        )

    def _day_start(self) -> datetime:
        start = usage_window_start(Role.CUSTOMER, self._clock())
        assert start is not None
        return start

    async def quota(self, user: CurrentUser) -> QuotaOut:
        await self._require_user(user)
        limits = await self._limits()
        remaining = {}
        async with self._uow_factory() as uow:
            jobs = TryOnJobRepository(uow.session)
            for kind, kinds in ((JobKind.IMAGE, IMAGE_KINDS), (JobKind.VIDEO, (JobKind.VIDEO,))):
                used = await jobs.count_completed_today(user.id, kinds, self._day_start())
                remaining[kind] = self._quota.remaining(used, kind, limits)
        return QuotaOut(
            image_remaining=remaining[JobKind.IMAGE],
            video_remaining=remaining[JobKind.VIDEO],
            reset_at=next_local_midnight(self._clock()),
            video_available=self._jobs is not None and self._jobs.provider.supports_video,
        )

    async def create_job(self, user: CurrentUser, cmd: CreateJobCmd, idem_key: str) -> JobResult:
        """B6 5-4: checks, cache, quota, a PENDING job, and the queue after the commit."""
        deps = self._job_deps()
        await self._require_user(user)
        async with self._uow_factory() as uow:
            await self._require_consent(uow, user)
        await deps.guard.ensure_available(Feature.TRYON_IMAGE, self._clock())
        await self._check_items(deps, JobKind(cmd.kind), cmd.variant_ids)
        limits = await self._limits()
        scope = f"tryon:{user.id}"
        async with self._uow_factory() as uow:
            await uow.advisory_lock(user_lock_key(user.id))
            jobs = TryOnJobRepository(uow.session)
            if replay := await self._replay(jobs, deps, idem_key, scope):
                job_id, cached = replay
            else:
                job_id, cached = await self._find_or_add(uow, user, cmd, limits)
                await self._remember(deps, idem_key, scope, job_id, cached)
                if not cached:
                    uow.after_commit(lambda: self._enqueue(deps, job_id))
                await uow.commit()
        return JobResult(job=await self._job_out(user, job_id), cached=cached)

    async def create_video(self, user: CurrentUser, job_id: UUID, idem_key: str) -> TryOnJobOut:
        """A short video from one of the customer's finished try-on pictures (UC13)."""
        deps = self._job_deps()
        await self._require_user(user)
        async with self._uow_factory() as uow:
            await self._require_consent(uow, user)
        if not deps.provider.supports_video:  # ADR 0041: the OpenAI try-on makes no videos
            raise AppError("FEATURE_DISABLED", "The try-on provider makes no videos")
        await deps.guard.ensure_available(Feature.TRYON_VIDEO, self._clock())
        limits = await self._limits()
        scope = f"tryon-video:{user.id}"
        async with self._uow_factory() as uow:
            await uow.advisory_lock(user_lock_key(user.id))
            jobs = TryOnJobRepository(uow.session)
            if replay := await self._replay(jobs, deps, idem_key, scope):
                video_id = replay[0]
            else:
                source = await jobs.get_owned(job_id, user.id)
                if source is None:
                    raise AppError("NOT_FOUND", "Job not found")
                if source.kind == JobKind.VIDEO or not _has_result(source):
                    raise AppError("TRYON_NOT_AVAILABLE", "A video needs a finished try-on picture")
                await self._ensure_quota(jobs, user, JobKind.VIDEO, (JobKind.VIDEO,), limits)
                video_id = uuid4()
                await jobs.add(
                    TryOnJob(
                        id=video_id,
                        user_id=user.id,
                        kind=JobKind.VIDEO,
                        status=JobStatus.PENDING,
                        source_job_id=source.id,
                    )
                )
                await self._remember(deps, idem_key, scope, video_id, cached=False)
                uow.after_commit(lambda: self._enqueue(deps, video_id))
                await uow.commit()
        return await self._job_out(user, video_id)

    async def _ensure_quota(
        self,
        jobs: TryOnJobRepository,
        user: CurrentUser,
        kind: JobKind,
        kinds: tuple[JobKind, ...],
        limits: QuotaLimits,
    ) -> None:
        used = await jobs.count_completed_today(user.id, kinds, self._day_start())
        try:
            self._quota.ensure_available(used, kind, limits)
        except QuotaExceeded as exc:
            reset_at = next_local_midnight(self._clock()).isoformat()
            raise AppError("QUOTA_EXCEEDED", str(exc), extensions={"reset_at": reset_at}) from exc

    async def _replay(
        self, jobs: TryOnJobRepository, deps: TryOnJobDeps, key: str, scope: str
    ) -> tuple[UUID, bool] | None:
        """The first answer given for this Idempotency-Key (B5 1-5)."""
        stored = await deps.idempotency.get(key, scope)
        if stored is None:
            return None
        job_id = UUID(stored["job_id"])
        if await jobs.get(job_id) is None:  # that request failed before its commit
            return None
        return job_id, bool(stored["cached"])

    @staticmethod
    async def _remember(
        deps: TryOnJobDeps, key: str, scope: str, job_id: UUID, cached: bool
    ) -> None:
        response = {"job_id": str(job_id), "cached": cached}
        await deps.idempotency.save(key, scope, response, IDEMPOTENCY_TTL_SECONDS)

    async def _find_or_add(
        self, uow: UnitOfWork, user: CurrentUser, cmd: CreateJobCmd, limits: QuotaLimits
    ) -> tuple[UUID, bool]:
        photo = await UserPhotoRepository(uow.session).get_live(cmd.photo_id, user.id)
        if photo is None:
            raise AppError("NOT_FOUND", "Photo not found")
        jobs = TryOnJobRepository(uow.session)
        if cached := await jobs.find_cached(user.id, photo.sha256, cmd.variant_ids):
            return cached.id, True  # no quota used (UC12.3)
        await self._ensure_quota(jobs, user, JobKind(cmd.kind), IMAGE_KINDS, limits)
        job = TryOnJob(
            id=uuid4(),
            user_id=user.id,
            kind=cmd.kind,
            status=JobStatus.PENDING,
            photo_id=photo.id,
        )
        await jobs.add(job, cmd.variant_ids)
        return job.id, False

    async def _check_items(self, deps: TryOnJobDeps, kind: JobKind, ids: list[UUID]) -> None:
        wanted = 2 if kind is JobKind.SET_IMAGE else 1
        if len(set(ids)) != wanted or len(ids) != wanted:
            code = "INVALID_SET" if kind is JobKind.SET_IMAGE else "VALIDATION_ERROR"
            raise AppError(code, f"{kind} takes {wanted} different variant(s)")
        infos = await self._variants(deps, ids)
        if len(infos) != wanted:
            raise AppError("TRYON_NOT_AVAILABLE", "Unknown product variant")
        if kind is JobKind.SET_IMAGE:
            try:
                self._set_rule.validate(list(infos.values()))
            except SetRuleViolation as exc:
                raise AppError(exc.code, exc.detail) from exc
        elif not all(info.can_try_on for info in infos.values()):
            raise AppError("TRYON_NOT_AVAILABLE", "This product cannot be tried on")

    async def _variants(self, deps: TryOnJobDeps, ids: list[UUID]) -> dict[UUID, VariantInfo]:
        found: dict[UUID, VariantInfo] = {}
        for start in range(0, len(ids), 30):  # at most 30 ids per call (B5 3-2)
            chunk = ",".join(str(i) for i in ids[start : start + 30])
            body = await deps.core.internal("/internal/v1/variants", {"ids": chunk})
            for item in body["items"]:
                info = VariantInfo.from_core(item)
                found[info.variant_id] = info
        return found

    async def _enqueue(self, deps: TryOnJobDeps, job_id: UUID) -> None:
        await deps.queue.enqueue(JOB_STREAM, "tryon.run", {"job_id": str(job_id)})

    # ------------------------------------------------------------------ reading jobs

    async def get_job(self, user: CurrentUser, id: UUID) -> TryOnJobOut:
        await self._require_user(user)
        return await self._job_out(user, id)

    async def history(self, user: CurrentUser, page: int) -> TryOnHistoryPage:
        await self._require_user(user)
        async with self._uow_factory() as uow:
            repo = TryOnJobRepository(uow.session)
            jobs, total = await repo.history(user.id, page, HISTORY_PAGE_SIZE)
            items = await _items_of(uow, jobs)
            uow.session.expunge_all()  # keep the loaded rows: leaving rolls back and expires
        return TryOnHistoryPage(
            items=await self._render(jobs, items),
            page=page,
            page_size=HISTORY_PAGE_SIZE,
            total=total,
        )

    async def _job_out(self, user: CurrentUser, id: UUID) -> TryOnJobOut:
        async with self._uow_factory() as uow:
            repo = TryOnJobRepository(uow.session)
            job = await repo.get_owned(id, user.id)
            if job is None:
                raise AppError("NOT_FOUND", "Job not found")  # never reveal existence
            items = await _items_of(uow, [job])
            uow.session.expunge_all()  # rendered outside the transaction: it calls core
        [out] = await self._render([job], items)
        return out

    async def _render(
        self, jobs: list[TryOnJob], items: dict[UUID, list[UUID]]
    ) -> list[TryOnJobOut]:
        """Product names and colors are read from core: only variant ids are stored (B4)."""
        ids = list(dict.fromkeys(v for job in jobs for v in items[job.id]))
        infos = await self._variants(self._job_deps(), ids) if ids else {}
        out = []
        for job in jobs:
            url = None
            if job.result_key and job.media_deleted_at is None:
                url = await self._storage.signed_url(
                    self._config.bucket, job.result_key, self._config.url_ttl
                )
            out.append(
                TryOnJobOut(
                    id=job.id,
                    kind=job.kind,
                    status=job.status,
                    items=[
                        JobItemOut(
                            variant_id=v,
                            product_name=infos[v].product_name if v in infos else "",
                            color=infos[v].color if v in infos else "",
                            product_id=infos[v].product_id if v in infos else None,
                            size=infos[v].size if v in infos else None,
                        )
                        for v in items[job.id]
                    ],
                    photo_id=job.photo_id,
                    source_job_id=job.source_job_id,
                    result_url=url,
                    error_code=job.error,
                    created_at=job.created_at,
                    completed_at=job.completed_at,
                )
            )
        return out

    # ------------------------------------------------------------------ webhook and progress

    async def handle_callback(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> None:
        deps = self._job_deps()
        result = deps.provider.parse_callback(body, headers, query)  # INVALID_SIGNATURE
        async with self._uow_factory() as uow:
            job = await TryOnJobRepository(uow.session).get_by_provider_ref(result.ref)
            job_id = job.id if job else None
        if job_id is None:
            logger.warning("Callback for unknown provider job %s", result.ref)
            return
        # After the lookup: nobody makes us download a file for a job that is not ours.
        await deps.results.apply(job_id, await deps.provider.resolve(result))

    async def stream(self, user: CurrentUser, id: UUID) -> AsyncIterator[JobEvent]:
        """The job's state at once, then every change until it finishes (B5 6-1)."""
        deps = self._job_deps()
        await self._require_user(user)
        await self._job_out(user, id)  # NOT_FOUND before the stream opens
        deadline = self._clock() + STREAM_LIMIT
        sent = None
        # Subscribe first, then read: a change between the two is not lost.
        updates = deps.notifier.subscribe(JOB_CHANNEL.format(id))
        try:
            async for _ in updates:
                job = await self._job_out(user, id)
                if job.status != sent:
                    sent = job.status
                    yield _job_event(job)
                if job.status in (JobStatus.COMPLETED, JobStatus.FAILED):
                    return
                if self._clock() >= deadline:
                    return
        finally:
            await updates.aclose()


def _has_result(job: TryOnJob) -> bool:
    return (
        job.status == JobStatus.COMPLETED
        and job.result_key is not None
        and job.media_deleted_at is None
    )


async def _items_of(uow: UnitOfWork, jobs: list[TryOnJob]) -> dict[UUID, list[UUID]]:
    """Variants per job. A video shows those of the picture it was made from, and a webcam
    snapshot those of its session (B4)."""
    repo = TryOnJobRepository(uow.session)
    roots = {}
    for job in jobs:
        source = await repo.get(job.source_job_id) if job.source_job_id else None
        roots[job.id] = source or job
    items = await repo.items(list({root.id for root in roots.values()}))
    sessions = [r.webcam_session_id for r in roots.values() if r.webcam_session_id]
    targets = await WebcamSessionRepository(uow.session).targets(sessions)
    return {
        job_id: targets[root.webcam_session_id] if root.webcam_session_id else items[root.id]
        for job_id, root in roots.items()
    }


def _job_event(job: TryOnJobOut) -> JobEvent:
    if job.status == JobStatus.COMPLETED:
        return JobEvent("job.completed", {"job": job.model_dump(mode="json")})
    if job.status == JobStatus.FAILED:
        return JobEvent("job.failed", {"status": job.status, "error_code": job.error_code})
    return JobEvent("job.status", {"status": job.status})
