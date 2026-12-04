"""UserRepository and AuthTokenRepository (B6 3-1). They never commit."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update

from core_api.core.repository import Repository
from core_api.domain.accounts import TokenKind
from core_api.models.identity import AuthToken, User


class UserRepository(Repository[User]):
    model = User

    async def emails(self, ids: Sequence[UUID]) -> dict[UUID, str]:
        rows = await self._session.execute(select(User.id, User.email).where(User.id.in_(ids)))
        return dict(rows.all())

    async def get_many(self, ids: Sequence[UUID]) -> list[User]:
        return list(await self._session.scalars(select(User).where(User.id.in_(ids))))

    async def get_by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email))

    async def lock(self, user_id: UUID) -> User | None:
        """Re-read the account and lock it until the transaction ends. Whatever issues or ends
        its sessions and links takes this lock before any token row, so they run one at a time:
        ending all sessions cannot miss one that is being opened (plan C1 2.9)."""
        return await self._session.get(
            User, user_id, populate_existing=True, with_for_update={"key_share": True}
        )  # FOR NO KEY UPDATE: rows that only reference the user stay free


class AuthTokenRepository(Repository[AuthToken]):
    """Also the TokenStore of OneTimeTokenService."""

    model = AuthToken

    async def add_token(
        self, user_id: UUID, kind: TokenKind, token_hash: str, expires_at: datetime
    ) -> None:
        await self.add(
            AuthToken(user_id=user_id, kind=kind, token_hash=token_hash, expires_at=expires_at)
        )

    async def owner_of(self, token_hash: str) -> UUID | None:
        """Without locking: the owner is locked first."""
        return await self._session.scalar(
            select(AuthToken.user_id).where(AuthToken.token_hash == token_hash)
        )

    async def get_by_hash(self, token_hash: str) -> AuthToken | None:
        """Locks the row: of two requests with one token, the second sees it used."""
        return await self._session.scalar(
            select(AuthToken)
            .where(AuthToken.token_hash == token_hash)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def revoke(self, token: AuthToken, now: datetime) -> None:
        """Used and expired: replaying it later does not count as reuse (plan C1 2.3)."""
        token.used_at = token.used_at or now
        token.expires_at = min(token.expires_at, now)

    async def revoke_all_refresh(self, user_id: UUID, now: datetime) -> None:
        await self._revoke_kinds(user_id, (TokenKind.REFRESH,), now)

    async def revoke_password_links(self, user_id: UUID, now: datetime) -> None:
        """Once a password is chosen, no older link may choose another."""
        await self._revoke_kinds(user_id, (TokenKind.RESET_PASSWORD, TokenKind.SET_PASSWORD), now)

    async def _revoke_kinds(
        self, user_id: UUID, kinds: tuple[TokenKind, ...], now: datetime
    ) -> None:
        await self._session.execute(
            update(AuthToken)
            .where(AuthToken.user_id == user_id, AuthToken.kind.in_(kinds))
            .values(
                used_at=func.coalesce(AuthToken.used_at, now),
                expires_at=func.least(AuthToken.expires_at, now),
            )
        )
