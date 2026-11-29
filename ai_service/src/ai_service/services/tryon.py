"""TryOnService (B6 4-2): consent (UC12.1) and the customer's saved photos (UC12.2, UC14.2)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser
from ai_service.core.settings_provider import SettingsProvider
from ai_service.core.uow import UnitOfWork
from ai_service.domain.images import EXTENSIONS, ImageRejected, ImageValidator
from ai_service.domain.roles import Role
from ai_service.models.tryon import UserPhoto
from ai_service.repositories.tryon import PhotoConsentRepository, UserPhotoRepository
from ai_service.schemas.tryon import ConsentOut, PhotoOut

logger = logging.getLogger(__name__)

MAX_PHOTOS = 3  # UC14.2
SIGNED_URL_TTL = 900  # plan 2.5
DEFAULT_TERMS_VERSION = "2026-11"


@dataclass(frozen=True)
class TryOnConfig:
    bucket: str = "tryon"
    url_ttl: int = SIGNED_URL_TTL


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
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._validator = validator
        self._settings = settings
        self._config = config or TryOnConfig()
        self._clock = clock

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

    async def list_photos(self, user: CurrentUser) -> list[PhotoOut]:
        await self._require_user(user)
        async with self._uow_factory() as uow:
            rows = [
                (p.id, p.object_key, p.created_at)
                for p in await UserPhotoRepository(uow.session).list_live(user.id)
            ]
        return [await self._photo_out(*row) for row in rows]

    async def delete_photo(self, user: CurrentUser, id: UUID) -> None:
        """File first, then the mark: a failure leaves the row, so deleting can be retried."""
        await self._require_user(user)
        async with self._uow_factory() as uow:
            photo = await UserPhotoRepository(uow.session).get_live(id, user.id)
            if photo is None:
                raise AppError("NOT_FOUND", "Photo not found")
            await self._storage.delete(self._config.bucket, photo.object_key)
            photo.deleted_at = self._clock()
            await uow.commit()

    async def _photo_out(self, id: UUID, key: str, created_at: datetime) -> PhotoOut:
        url = await self._storage.signed_url(self._config.bucket, key, self._config.url_ttl)
        return PhotoOut(id=id, url=url, created_at=created_at)
