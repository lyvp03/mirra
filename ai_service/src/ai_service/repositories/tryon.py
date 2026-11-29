"""PhotoConsentRepository and UserPhotoRepository (B6 4-2). They never commit."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.models.tryon import PhotoConsent, UserPhoto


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

    async def find_expired(self, before: datetime) -> list[UserPhoto]:
        result = await self._session.scalars(
            select(UserPhoto).where(UserPhoto.created_at < before, UserPhoto.deleted_at.is_(None))
        )
        return list(result)
