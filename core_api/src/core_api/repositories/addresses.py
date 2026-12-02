"""AddressRepository (B6 3-1): the address book of one user. It never commits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select, update

from core_api.core.repository import Repository
from core_api.models.addresses import Address


class AddressRepository(Repository[Address]):
    model = Address

    async def list_by_user(self, user_id: UUID) -> list[Address]:
        """The default first, then the newest (plan C4 section 2)."""
        query = (
            select(Address)
            .where(Address.user_id == user_id)
            .order_by(Address.is_default.desc(), Address.created_at.desc(), Address.id)
        )
        return list(await self._session.scalars(query))

    async def count_by_user(self, user_id: UUID) -> int:
        query = select(func.count()).select_from(Address).where(Address.user_id == user_id)
        return int(await self._session.scalar(query) or 0)

    async def get_owned(self, user_id: UUID, id: UUID) -> Address | None:
        """None as well when the address belongs to someone else."""
        query = select(Address).where(Address.id == id, Address.user_id == user_id)
        return await self._session.scalar(query)

    async def clear_default(self, user_id: UUID) -> None:
        """Before another address becomes the default: one per user (B4)."""
        await self._session.execute(
            update(Address)
            .where(Address.user_id == user_id, Address.is_default)
            .values(is_default=False)
            .execution_options(synchronize_session="fetch")
        )
