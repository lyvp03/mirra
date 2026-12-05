"""Try-on repositories (B6 4-2). They never commit."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.domain.tryon import OPEN_STATUSES, QUOTA_STATUSES, JobKind, JobStatus
from ai_service.models.tryon import PhotoConsent, TryOnJob, TryOnJobItem, UserPhoto


class PhotoConsentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: UUID, terms_version: str) -> PhotoConsent | None:
        return await self._session.scalar(
            select(PhotoConsent).where(
                PhotoConsent.user_id == user_id, PhotoConsent.terms_version == terms_version
            )
        )

    async def add(self, user_id: UUID, terms_version: str) -> None:
        """Accepting the same version twice keeps the first record."""
        await self._session.execute(
            insert(PhotoConsent)
            .values(user_id=user_id, terms_version=terms_version)
            .on_conflict_do_nothing(index_elements=["user_id", "terms_version"])
        )


class UserPhotoRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, photo: UserPhoto) -> UserPhoto:
        self._session.add(photo)
        await self._session.flush()
        await self._session.refresh(photo)
        return photo

    async def get_live(self, id: UUID, user_id: UUID) -> UserPhoto | None:
        """The user's own photo whose file still exists."""
        return await self._session.scalar(
            select(UserPhoto).where(
                UserPhoto.id == id,
                UserPhoto.user_id == user_id,
                UserPhoto.deleted_at.is_(None),
            )
        )

    async def list_live(self, user_id: UUID) -> list[UserPhoto]:
        result = await self._session.scalars(
            select(UserPhoto)
            .where(UserPhoto.user_id == user_id, UserPhoto.deleted_at.is_(None))
            .order_by(UserPhoto.created_at.desc())
        )
        return list(result)

    async def get(self, id: UUID) -> UserPhoto | None:
        return await self._session.get(UserPhoto, id)

    async def find_expired(self, before: datetime) -> list[UserPhoto]:
        result = await self._session.scalars(
            select(UserPhoto).where(UserPhoto.created_at < before, UserPhoto.deleted_at.is_(None))
        )
        return list(result)


class TryOnJobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, job: TryOnJob, variant_ids: Sequence[UUID] = ()) -> TryOnJob:
        self._session.add(job)
        await self._session.flush()
        self._session.add_all(TryOnJobItem(job_id=job.id, variant_id=v) for v in variant_ids)
        await self._session.flush()
        await self._session.refresh(job)
        return job

    async def get(self, id: UUID) -> TryOnJob | None:
        return await self._session.get(TryOnJob, id)

    async def get_owned(self, id: UUID, user_id: UUID) -> TryOnJob | None:
        job = await self.get(id)
        return job if job and job.user_id == user_id else None

    async def get_for_update(self, id: UUID) -> TryOnJob | None:
        """Locks the row: a webhook and the sweeper cannot both finish the job."""
        return await self._session.scalar(
            select(TryOnJob)
            .where(TryOnJob.id == id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def get_by_provider_ref(self, ref: str) -> TryOnJob | None:
        return await self._session.scalar(select(TryOnJob).where(TryOnJob.provider_ref == ref))

    async def items(self, job_ids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        rows = await self._session.execute(
            select(TryOnJobItem.job_id, TryOnJobItem.variant_id)
            .where(TryOnJobItem.job_id.in_(job_ids))
            .order_by(TryOnJobItem.job_id, TryOnJobItem.variant_id)
        )
        found: dict[UUID, list[UUID]] = {job_id: [] for job_id in job_ids}
        for job_id, variant_id in rows:
            found[job_id].append(variant_id)
        return found

    async def find_cached(
        self, user_id: UUID, photo_sha256: str, variant_ids: Sequence[UUID]
    ) -> TryOnJob | None:
        """The user's completed job on the same photo bytes and exactly these variants, whose
        result file still exists (plan 2.2)."""
        candidates = await self._session.scalars(
            select(TryOnJob)
            .join(UserPhoto, UserPhoto.id == TryOnJob.photo_id)
            .where(
                TryOnJob.user_id == user_id,
                UserPhoto.sha256 == photo_sha256,
                TryOnJob.status == JobStatus.COMPLETED,
                TryOnJob.result_key.is_not(None),
                TryOnJob.media_deleted_at.is_(None),
            )
            .order_by(TryOnJob.created_at.desc())
        )
        jobs = list(candidates)
        items = await self.items([j.id for j in jobs])
        wanted = sorted(variant_ids)
        return next((j for j in jobs if sorted(items[j.id]) == wanted), None)

    async def count_completed_today(
        self, user_id: UUID, kinds: Sequence[JobKind], day_start: datetime
    ) -> int:
        """Uses of today's quota: completed jobs and jobs still in flight (ADR 0012)."""
        count = await self._session.scalar(
            select(func.count())
            .select_from(TryOnJob)
            .where(
                TryOnJob.user_id == user_id,
                TryOnJob.kind.in_(kinds),
                TryOnJob.status.in_(QUOTA_STATUSES),
                TryOnJob.created_at >= day_start,
            )
        )
        return int(count or 0)

    async def find_stale(self, before: datetime) -> list[TryOnJob]:
        result = await self._session.scalars(
            select(TryOnJob).where(TryOnJob.status.in_(OPEN_STATUSES), TryOnJob.created_at < before)
        )
        return list(result)

    async def find_processing(self, since: datetime) -> list[TryOnJob]:
        """Jobs at the provider that are not stale yet (polling)."""
        result = await self._session.scalars(
            select(TryOnJob).where(
                TryOnJob.status == JobStatus.PROCESSING, TryOnJob.created_at >= since
            )
        )
        return list(result)

    async def history(self, user_id: UUID, page: int, size: int) -> tuple[list[TryOnJob], int]:
        """Completed jobs whose result still exists, newest first (UC14.1)."""
        where = (
            TryOnJob.user_id == user_id,
            TryOnJob.status == JobStatus.COMPLETED,
            TryOnJob.result_key.is_not(None),
            TryOnJob.media_deleted_at.is_(None),
        )
        total = await self._session.scalar(select(func.count()).select_from(TryOnJob).where(*where))
        rows = await self._session.scalars(
            select(TryOnJob)
            .where(*where)
            .order_by(TryOnJob.created_at.desc(), TryOnJob.id)
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(rows), int(total or 0)

    async def count_by_kind_status(
        self, first: datetime, after: datetime
    ) -> list[tuple[str, str, int]]:
        """Jobs created in [first, after), for the usage summary (UC26)."""
        rows = await self._session.execute(
            select(TryOnJob.kind, TryOnJob.status, func.count())
            .where(TryOnJob.created_at >= first, TryOnJob.created_at < after)
            .group_by(TryOnJob.kind, TryOnJob.status)
        )
        return [(kind, status, count) for kind, status, count in rows]

    async def tried_pairs(
        self, first: datetime, after: datetime, limit: int
    ) -> list[tuple[UUID, UUID, datetime]]:
        """(user, variant, first completion) of the jobs completed in [first, after), earliest
        first, at most `limit` pairs: what core joins with its orders for the try-on conversion
        (plan c9 D17). Webcam snapshots have no job items and are left out."""
        earliest = func.min(TryOnJob.completed_at)
        rows = await self._session.execute(
            select(TryOnJob.user_id, TryOnJobItem.variant_id, earliest)
            .join(TryOnJobItem, TryOnJobItem.job_id == TryOnJob.id)
            .where(
                TryOnJob.status == JobStatus.COMPLETED,
                TryOnJob.completed_at >= first,
                TryOnJob.completed_at < after,
            )
            .group_by(TryOnJob.user_id, TryOnJobItem.variant_id)
            .order_by(earliest, TryOnJob.user_id, TryOnJobItem.variant_id)
            .limit(limit)
        )
        return [(user_id, variant_id, at) for user_id, variant_id, at in rows]

    async def find_expired_media(self, before: datetime) -> list[TryOnJob]:
        """Jobs created before `before` whose result file still exists (UC30)."""
        result = await self._session.scalars(
            select(TryOnJob).where(
                TryOnJob.created_at < before,
                TryOnJob.result_key.is_not(None),
                TryOnJob.media_deleted_at.is_(None),
            )
        )
        return list(result)

    async def results_from_photo(self, photo_id: UUID) -> list[TryOnJob]:
        """Jobs made from a photo, and the videos made from those jobs (UC14.2)."""
        from_photo = select(TryOnJob.id).where(TryOnJob.photo_id == photo_id)
        result = await self._session.scalars(
            select(TryOnJob).where(
                (TryOnJob.photo_id == photo_id) | TryOnJob.source_job_id.in_(from_photo)
            )
        )
        return list(result)
