"""AccountAdminService (B6 3-1; UC24, UC25; plan C9 rules 2-4, D1-D10): customers looked up and
locked, Staff and Admin accounts invited, changed, locked and unlocked.

Every method is one unit of work. A lock ends the account's refresh tokens and password links
in the same transaction; its access tokens run out within 15 minutes (D9: no mail). Every write
to a staff account first takes the `admins` advisory lock, so two Admins cannot remove the last
active Admin between them (rule 3); the target's row is locked after it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from core_api.adapters.email import EmailQueue
from core_api.core.errors import AppError
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import (
    ADMINS_LOCK,
    StaffGuard,
    StaffRefusal,
    TokenKind,
    UserStatus,
    next_status_on_unlock,
    normalise_email,
)
from core_api.domain.roles import Role
from core_api.models.identity import AuthToken, User
from core_api.repositories.identity import AuthTokenRepository, CustomerStats, UserRepository
from core_api.repositories.orders import OrderRepository
from core_api.schemas.accounts import (
    CustomerDetail,
    CustomerRow,
    Invitation,
    InviteCmd,
    RecentOrder,
    StaffPatch,
    StaffRow,
)
from core_api.services.auth import email_taken, end_sessions_and_links, send_link

logger = logging.getLogger(__name__)

RECENT_ORDERS = 10
_STAFF_ROLES = (Role.STAFF, Role.ADMIN)
_REFUSALS = {
    StaffRefusal.SELF: "Not on your own account",
    StaffRefusal.LAST_ADMIN: "At least one active Admin must remain",
    StaffRefusal.NOT_INVITED: "Only an invited account gets a new link",
}


class AccountAdminService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        emails: EmailQueue,
        web_url: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._emails = emails
        self._web_url = web_url
        self._clock = clock
        self._guard = StaffGuard()

    # ------------------------------------------------------------------ customers (UC24)

    async def search_customers(
        self, q: str, status: UserStatus | None, page: int, page_size: int
    ) -> Page[CustomerRow]:
        async with self._uow_factory() as uow:
            users = UserRepository(uow.session)
            found = await users.search_customers(q, status, page, page_size)
            stats = await users.customer_stats([user.id for user in found.items])
            rows = [_customer_row(user, stats.get(user.id)) for user in found.items]
        return Page(rows, found.page, found.page_size, found.total)

    async def get_customer(self, id: UUID) -> CustomerDetail:
        """A customer with orders by status and the last ten; anyone else is NOT_FOUND."""
        async with self._uow_factory() as uow:
            users = UserRepository(uow.session)
            user = await users.get(id)
            if user is None or user.role != Role.CUSTOMER:
                raise AppError("NOT_FOUND", "No such customer")
            stats = await users.customer_stats([id])
            orders = OrderRepository(uow.session)
            recent = [
                RecentOrder(
                    id=order.id,
                    code=order.code,
                    status=order.status,
                    total=total,
                    created_at=order.created_at,
                )
                for order, total in await orders.recent_of_user(id, RECENT_ORDERS)
            ]
            by_status = await orders.status_counts_of_user(id)
            row = _customer_row(user, stats.get(id))
        return CustomerDetail(**row.model_dump(), recent_orders=recent, orders_by_status=by_status)

    async def set_customer_locked(
        self, id: UUID, locked: bool, reason: str | None, actor: CurrentUser
    ) -> CustomerRow:
        """Idempotent. Locking ends the sessions and links; orders, carts and conversations stay
        as they are (UC24.2)."""
        async with self._uow_factory() as uow:
            users = UserRepository(uow.session)
            user = await users.lock(id)
            if user is None or user.role != Role.CUSTOMER:
                raise AppError("NOT_FOUND", "No such customer")
            if locked:
                user.status, user.locked_reason = UserStatus.LOCKED, reason
                await end_sessions_and_links(uow, user, self._clock())
            else:
                user.status, user.locked_reason = UserStatus.ACTIVE, None
            stats = await users.customer_stats([id])
            row = _customer_row(user, stats.get(id))
            await uow.commit()
        _audit(actor, "customer.lock" if locked else "customer.unlock", id)
        return row

    # ------------------------------------------------------------------ staff (UC25)

    async def list_staff(self, page: int, page_size: int, actor: CurrentUser) -> Page[StaffRow]:
        async with self._uow_factory() as uow:
            found = await UserRepository(uow.session).staff(page, page_size)
            links = await AuthTokenRepository(uow.session).latest(
                [u.id for u in found.items if u.status == UserStatus.INVITED],
                TokenKind.SET_PASSWORD,
            )
            now = self._clock()
            rows = [self._staff_row(u, actor, links.get(u.id), now) for u in found.items]
        return Page(rows, found.page, found.page_size, found.total)

    async def invite_staff(self, cmd: InviteCmd, actor: CurrentUser) -> StaffRow:
        """INVITED with a 24 h `SET_PASSWORD` link, mailed as STAFF_INVITE after the commit. An
        e-mail any account has is EMAIL_TAKEN, a customer's too (D6)."""
        email = normalise_email(cmd.email)
        async with self._uow_factory() as uow:
            users = UserRepository(uow.session)
            if await users.get_by_email(email) is not None:
                raise email_taken()
            user = User(
                email=email,
                password_hash=None,
                full_name=cmd.full_name,
                phone=cmd.phone,
                role=cmd.role,
                status=UserStatus.INVITED,
            )
            try:
                await users.add(user)
            except IntegrityError as exc:  # invited or registered a moment ago
                raise email_taken() from exc
            await self._send_invitation(uow, user)
            row = await self._row_with_link(uow, user, actor)
            await uow.commit()
        _audit(actor, "staff.invite", user.id, {"role": str(cmd.role)})
        return row

    async def resend_invitation(self, id: UUID, actor: CurrentUser) -> None:
        """D5: older links of the account stop working; a new 24 h link is mailed."""
        async with self._uow_factory() as uow:
            await uow.advisory_lock(ADMINS_LOCK)
            user = await self._staff_member(uow, id)
            if user.status != UserStatus.INVITED:
                raise _refused(StaffRefusal.NOT_INVITED)
            await AuthTokenRepository(uow.session).revoke_password_links(user.id, self._clock())
            await self._send_invitation(uow, user)
            await uow.commit()
        _audit(actor, "staff.invitation", id)

    async def update_staff(self, id: UUID, cmd: StaffPatch, actor: CurrentUser) -> StaffRow:
        """Name, phone and role; the e-mail stays (D7). A new role ends the refresh tokens, so
        the next access token carries it (D8). No one changes their own role, and the last
        active Admin stays one (D4)."""
        async with self._uow_factory() as uow:
            await uow.advisory_lock(ADMINS_LOCK)
            user = await self._staff_member(uow, id)
            fields = sorted(cmd.model_fields_set)
            if cmd.role is not None and cmd.role != user.role:
                await self._check(uow, actor, user, removes_admin=_is_active_admin(user))
                user.role = cmd.role
                await AuthTokenRepository(uow.session).revoke_all_refresh(user.id, self._clock())
            if cmd.full_name is not None:
                user.full_name = cmd.full_name
            if "phone" in cmd.model_fields_set:
                user.phone = cmd.phone
            row = await self._row_with_link(uow, user, actor)
            await uow.commit()
        _audit(actor, "staff.update", id, {"fields": fields})
        return row

    async def set_staff_locked(
        self, id: UUID, locked: bool, reason: str | None, actor: CurrentUser
    ) -> StaffRow:
        """Locking ends sessions and links (it also revokes an invitation, D5); unlocking gives
        ACTIVE back, or INVITED with a new link to an account that never chose a password.
        Neither on yourself; the last active Admin cannot be locked (D4)."""
        async with self._uow_factory() as uow:
            await uow.advisory_lock(ADMINS_LOCK)
            user = await self._staff_member(uow, id)
            await self._check(uow, actor, user, removes_admin=locked and _is_active_admin(user))
            if locked:
                if user.status != UserStatus.LOCKED:
                    user.status = UserStatus.LOCKED
                    await end_sessions_and_links(uow, user, self._clock())
                user.locked_reason = reason
            elif user.status == UserStatus.LOCKED:
                user.status = next_status_on_unlock(user.password_hash is not None)
                user.locked_reason = None
                if user.status == UserStatus.INVITED:
                    await self._send_invitation(uow, user)
            row = await self._row_with_link(uow, user, actor)
            await uow.commit()
        _audit(actor, "staff.lock" if locked else "staff.unlock", id)
        return row

    # ------------------------------------------------------------------ helpers

    async def _staff_member(self, uow: UnitOfWork, id: UUID) -> User:
        user = await UserRepository(uow.session).lock(id)
        if user is None or user.role not in _STAFF_ROLES:
            raise AppError("NOT_FOUND", "No such staff account")
        return user

    async def _check(
        self, uow: UnitOfWork, actor: CurrentUser, target: User, *, removes_admin: bool
    ) -> None:
        """Under the `admins` lock: StaffGuard, then the actor must still be an active Admin (one
        locked a moment ago keeps a valid access token for up to 15 minutes)."""
        users = UserRepository(uow.session)
        refusal = self._guard.check(
            actor_id=actor.id,
            target_id=target.id,
            removes_admin=removes_admin,
            active_admins=await users.active_admin_count() if removes_admin else 0,
        )
        if refusal is not None:
            raise _refused(refusal)
        me = await users.get(actor.id)
        if me is None or me.status != UserStatus.ACTIVE or me.role != Role.ADMIN:
            raise AppError("ACCOUNT_LOCKED", "Your account can no longer do this")

    async def _send_invitation(self, uow: UnitOfWork, user: User) -> None:
        await send_link(uow, user, TokenKind.SET_PASSWORD, self._emails, self._web_url, self._clock)

    async def _row_with_link(self, uow: UnitOfWork, user: User, actor: CurrentUser) -> StaffRow:
        await uow.session.flush()
        links = await AuthTokenRepository(uow.session).latest([user.id], TokenKind.SET_PASSWORD)
        return self._staff_row(user, actor, links.get(user.id), self._clock())

    @staticmethod
    def _staff_row(
        user: User, actor: CurrentUser, link: AuthToken | None, now: datetime
    ) -> StaffRow:
        invitation = None
        if user.status == UserStatus.INVITED and link is not None:
            invitation = Invitation(
                expires_at=link.expires_at,
                expired=link.used_at is not None or link.expires_at <= now,
            )
        return StaffRow(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            phone=user.phone,
            role=user.role,
            status=user.status,
            locked_reason=user.locked_reason,
            created_at=user.created_at,
            is_self=user.id == actor.id,
            invitation=invitation,
        )


def _is_active_admin(user: User) -> bool:
    return user.role == Role.ADMIN and user.status == UserStatus.ACTIVE


def _customer_row(user: User, stats: CustomerStats | None) -> CustomerRow:
    return CustomerRow(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        status=user.status,
        locked_reason=user.locked_reason,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at,
        order_count=stats.order_count if stats else 0,
        total_spent=stats.total_spent if stats else 0,
        last_order_at=stats.last_order_at if stats else None,
    )


def _refused(refusal: StaffRefusal) -> AppError:
    return AppError("VALIDATION_ERROR", _REFUSALS[refusal], extensions={"reason": refusal.value})


def _audit(actor: CurrentUser, action: str, user_id: UUID, extra: dict[str, Any] | None = None):
    """A structured log line per write (plan C9 rule 7); no table holds it."""
    line = {
        "actor_id": str(actor.id),
        "role": str(actor.role),
        "action": action,
        "user_id": str(user_id),
        **(extra or {}),
    }
    logger.info("accounts.audit %s", json.dumps(line, ensure_ascii=False))
