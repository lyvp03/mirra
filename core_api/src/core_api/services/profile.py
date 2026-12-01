"""ProfileService (B6 3-1). Reading the own account arrives with sign-in; editing it, passwords
and addresses with UC04 (roadmap C4)."""

from __future__ import annotations

from collections.abc import Callable

from core_api.core.errors import AppError
from core_api.core.security import CurrentUser
from core_api.core.uow import UnitOfWork
from core_api.repositories.identity import UserRepository
from core_api.schemas.identity import UserOut
from core_api.services.auth import user_out


class ProfileService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    async def get_me(self, user: CurrentUser) -> UserOut:
        async with self._uow_factory() as uow:
            account = await UserRepository(uow.session).get(user.id)
            if account is None:
                raise AppError("UNAUTHENTICATED", "The account no longer exists")
            return user_out(account)
