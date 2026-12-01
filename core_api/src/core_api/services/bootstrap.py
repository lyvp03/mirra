"""The first Admin account, from environment variables (B4 8-3). Safe to run again."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from core_api.adapters.passwords import PasswordHasher
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import (
    MAX_PASSWORD_LENGTH,
    PasswordPolicy,
    UserStatus,
    is_email,
    normalise_email,
)
from core_api.domain.roles import Role
from core_api.models.identity import User
from core_api.repositories.identity import UserRepository

logger = logging.getLogger(__name__)


async def create_first_admin(
    uow_factory: Callable[[], UnitOfWork],
    hasher: PasswordHasher,
    email: str,
    password: str,
    full_name: str,
) -> bool:
    """True when the account was created; an existing account is never changed."""
    email = normalise_email(email)
    # The same rules as signing in, or the account could never be used.
    usable = PasswordPolicy().is_strong_enough(password) and len(password) <= MAX_PASSWORD_LENGTH
    if not is_email(email) or not usable:
        raise ValueError("ADMIN_EMAIL and an ADMIN_PASSWORD of 8 to 128 characters are needed")
    async with uow_factory() as uow:
        users = UserRepository(uow.session)
        existing = await users.get_by_email(email)
        if existing is not None:
            logger.warning("%s already has a %s account; nothing changed", email, existing.role)
            return False
        await users.add(
            User(
                email=email,
                password_hash=await hasher.hash(password),
                full_name=full_name,
                role=Role.ADMIN,
                status=UserStatus.ACTIVE,
                email_verified_at=datetime.now(UTC),
            )
        )
        await uow.commit()
    return True
