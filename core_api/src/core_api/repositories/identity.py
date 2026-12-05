"""UserRepository and AuthTokenRepository (B6 3-1). They never commit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on

from core_api.core.repository import Page, Repository
from core_api.domain.accounts import TokenKind, UserStatus
from core_api.domain.roles import Role
from core_api.models.identity import AuthToken, User
from core_api.models.orders import Order, OrderItem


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

    # ------------------------------------------------------------------ administration (C9)

    async def search_customers(
        self, q: str, status: str | None, page: int, size: int
    ) -> Page[User]:
        """UC24.1: customers newest first; `q` is part of the name or e-mail, or the start of
        the phone number."""
        query = select(User).where(User.role == Role.CUSTOMER)
        if status is not None:
            query = query.where(User.status == status)
        needle = q.strip()
        if needle:
            escaped = _escaped(needle.lower())
            query = query.where(
                or_(
                    func.lower(User.full_name).like(f"%{escaped}%", escape="\\"),
                    User.email.like(f"%{escaped}%", escape="\\"),
                    User.phone.like(f"{_escaped(needle)}%", escape="\\"),
                )
            )
        return await self.page(query.order_by(User.created_at.desc(), User.id), page, size)

    async def customer_stats(self, ids: Sequence[UUID]) -> dict[UUID, CustomerStats]:
        """Orders per customer: how many, what the delivered ones cost with shipping, the last
        one's time. Customers without orders are absent."""
        if not ids:
            return {}
        subtotals = (
            select(
                OrderItem.order_id, func.sum(OrderItem.unit_price * OrderItem.quantity).label("s")
            )
            .group_by(OrderItem.order_id)
            .subquery()
        )
        delivered = case((Order.status == "DELIVERED", subtotals.c.s + Order.shipping_fee), else_=0)
        query = (
            select(Order.user_id, func.count(), func.sum(delivered), func.max(Order.created_at))
            .join(subtotals, subtotals.c.order_id == Order.id)
            .where(Order.user_id.in_(ids))
            .group_by(Order.user_id)
        )
        rows = await self._session.execute(query)
        return {
            user: CustomerStats(int(count), int(spent or 0), last)
            for user, count, spent, last in rows
        }

    async def staff(self, page: int, size: int) -> Page[User]:
        """UC25: Staff and Admin accounts, newest first."""
        query = select(User).where(User.role.in_((Role.STAFF, Role.ADMIN)))
        return await self.page(query.order_by(User.created_at.desc(), User.id), page, size)

    async def active_admin_count(self) -> int:
        """Counted under the `admins` advisory lock, which every staff write takes first."""
        query = select(func.count()).where(
            User.role == Role.ADMIN, User.status == UserStatus.ACTIVE
        )
        return int(await self._session.scalar(query) or 0)


@dataclass(frozen=True)
class CustomerStats:
    order_count: int
    total_spent: int  # delivered orders, items and shipping
    last_order_at: datetime | None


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

    async def latest(self, user_ids: Sequence[UUID], kind: TokenKind) -> dict[UUID, AuthToken]:
        """The newest token of this kind per user (the invitation of A09)."""
        if not user_ids:
            return {}
        query = (
            select(AuthToken)
            .where(AuthToken.user_id.in_(user_ids), AuthToken.kind == kind)
            .order_by(AuthToken.user_id, AuthToken.expires_at.desc(), AuthToken.id)
            .ext(distinct_on(AuthToken.user_id))
        )
        return {token.user_id: token for token in await self._session.scalars(query)}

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


def _escaped(needle: str) -> str:
    """LIKE wildcards typed by staff are literal characters."""
    return needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
