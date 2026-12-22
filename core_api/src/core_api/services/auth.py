"""AuthService (B6 3-1; UC01-UC03, UC25): accounts, sessions and the links sent by e-mail.

Every method is one unit of work; mails are queued after the commit.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError

from core_api.adapters.email import EmailQueue
from core_api.adapters.login_throttle import LoginThrottle
from core_api.adapters.passwords import PasswordHasher
from core_api.core.errors import AppError
from core_api.core.security import ACCESS_TTL, CurrentUser, TokenSigner
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import (
    TOKEN_LIFETIMES,
    EmailTemplate,
    PasswordPolicy,
    TokenKind,
    UserStatus,
    normalise_email,
)
from core_api.domain.roles import Role
from core_api.domain.tokens import OneTimeTokenService, TokenRejected, TokenRejection, hash_token
from core_api.models.identity import User
from core_api.repositories.identity import AuthTokenRepository, UserRepository
from core_api.schemas.identity import RegisterCmd, UserOut


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    expires_in: int  # seconds the access token lives
    refresh_token: str
    refresh_max_age: int  # seconds


@dataclass(frozen=True)
class AuthDeps:
    uow_factory: Callable[[], UnitOfWork]
    hasher: PasswordHasher
    throttle: LoginThrottle
    signer: TokenSigner
    emails: EmailQueue
    web_url: str  # where the links in e-mails point


class AuthService:
    def __init__(
        self, deps: AuthDeps, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._deps = deps
        self._clock = clock
        self._policy = PasswordPolicy()
        self._decoy_hash: str | None = None

    # ------------------------------------------------------------------ UC01

    async def register(self, cmd: RegisterCmd) -> UserOut:
        password_hash = await self._hash_new(cmd.password)
        email = normalise_email(cmd.email)
        async with self._deps.uow_factory() as uow:
            users = UserRepository(uow.session)
            if await users.get_by_email(email) is not None:
                raise email_taken()
            user = User(
                email=email,
                password_hash=password_hash,
                full_name=cmd.full_name,
                phone=cmd.phone,
                role=Role.CUSTOMER,
                status=UserStatus.ACTIVE,
            )
            try:
                await users.add(user)
            except IntegrityError as exc:  # registered a moment ago by another request
                raise email_taken() from exc
            await self._send_link(uow, user, TokenKind.VERIFY_EMAIL)
            out = user_out(user)
            await uow.commit()
        return out

    async def verify_email(self, token: str) -> None:
        async with self._deps.uow_factory() as uow:
            user = await self._consume_link(uow, token, TokenKind.VERIFY_EMAIL)
            user.email_verified_at = user.email_verified_at or self._clock()
            await uow.commit()

    async def resend_verification(self, user: CurrentUser) -> None:
        async with self._deps.uow_factory() as uow:
            account = await UserRepository(uow.session).get(user.id)
            if account is None:
                raise AppError("UNAUTHENTICATED", "The account no longer exists")
            if account.email_verified_at is None:
                await self._send_link(uow, account, TokenKind.VERIFY_EMAIL)
                await uow.commit()

    # ------------------------------------------------------------------ UC02

    async def login(self, email: str, password: str, ip: str) -> TokenPair:
        email = normalise_email(email)
        await self._deps.throttle.check(email, ip)
        async with self._deps.uow_factory() as uow:
            found = await UserRepository(uow.session).get_by_email(email)
            user_id, stored = (found.id, found.password_hash) if found else (None, None)
        # No connection is held while hashing, which is slow on purpose. An unknown address
        # costs the same time as a wrong password.
        matches = await self._deps.hasher.verify(password, stored or await self._decoy())
        if user_id is None or stored is None or not matches:
            raise await self._wrong_password(email, ip)
        async with self._deps.uow_factory() as uow:
            user = await UserRepository(uow.session).lock(user_id)
            if user is None or user.password_hash != stored:  # changed while it was checked
                raise await self._wrong_password(email, ip)
            await self._deps.throttle.reset(email)
            if user.status != UserStatus.ACTIVE:
                raise AppError("ACCOUNT_LOCKED", "The account is locked")
            pair = await self._open_session(uow, user)
            await uow.commit()
        return pair

    async def refresh(self, raw_refresh: str) -> TokenPair:
        """A new access token and a new refresh token for a used one (B5 2-1)."""
        async with self._deps.uow_factory() as uow:
            repo = AuthTokenRepository(uow.session)
            user = await self._lock_owner(uow, raw_refresh)
            try:
                await self._tokens(repo).consume(raw_refresh, TokenKind.REFRESH)
            except TokenRejected as exc:
                if exc.reason is TokenRejection.USED:  # stolen or replayed: end every session
                    assert exc.user_id is not None
                    await repo.revoke_all_refresh(exc.user_id, self._clock())
                    await uow.commit()
                raise AppError("UNAUTHENTICATED", f"Refresh token {exc.reason}") from exc
            assert user is not None  # a token that was consumed has an owner
            if user.status != UserStatus.ACTIVE:
                await repo.revoke_all_refresh(user.id, self._clock())
                await uow.commit()
                raise AppError("ACCOUNT_LOCKED", "The account is locked")
            pair = await self._open_session(uow, user)
            await uow.commit()
        return pair

    async def logout(self, raw_refresh: str) -> None:
        async with self._deps.uow_factory() as uow:
            if await self._lock_owner(uow, raw_refresh) is None:
                return
            repo = AuthTokenRepository(uow.session)
            token = await repo.get_by_hash(hash_token(raw_refresh))
            if token is None or token.kind != TokenKind.REFRESH:
                return
            now = self._clock()
            if token.used_at is not None and token.expires_at > now:
                # Rotated: someone else holds its successor, which is reuse (B5 2-1).
                await repo.revoke_all_refresh(token.user_id, now)
            else:
                await repo.revoke(token, now)
            await uow.commit()

    # ------------------------------------------------------------------ UC03, UC25

    async def forgot_password(self, email: str) -> None:
        """Says nothing about whether the account exists."""
        async with self._deps.uow_factory() as uow:
            user = await UserRepository(uow.session).get_by_email(normalise_email(email))
            if user is not None and user.status == UserStatus.ACTIVE:
                await self._send_link(uow, user, TokenKind.RESET_PASSWORD)
                await uow.commit()

    async def reset_password(self, token: str, new_password: str) -> None:
        password_hash = await self._hash_new(new_password)  # first: a weak one keeps the link
        async with self._deps.uow_factory() as uow:
            user = await self._consume_link(uow, token, TokenKind.RESET_PASSWORD)
            user.password_hash = password_hash
            await self._end_sessions_and_links(uow, user)
            email = user.email
            await uow.commit()
        await self._deps.throttle.reset(email)

    async def set_password(self, token: str, password: str) -> None:
        """Invited staff choose a password from the link they received."""
        password_hash = await self._hash_new(password)
        async with self._deps.uow_factory() as uow:
            user = await self._consume_link(uow, token, TokenKind.SET_PASSWORD)
            user.password_hash = password_hash
            if user.status == UserStatus.INVITED:
                user.status = UserStatus.ACTIVE
            user.email_verified_at = user.email_verified_at or self._clock()
            await self._end_sessions_and_links(uow, user)
            await uow.commit()

    # ------------------------------------------------------------------ helpers

    def _tokens(self, repo: AuthTokenRepository) -> OneTimeTokenService:
        return OneTimeTokenService(repo, self._clock)

    async def _hash_new(self, password: str) -> str:
        if not self._policy.is_strong_enough(password):
            raise AppError("WEAK_PASSWORD", "Use at least 8 characters")
        return await self._deps.hasher.hash(password)

    async def _decoy(self) -> str:
        if self._decoy_hash is None:
            self._decoy_hash = await self._deps.hasher.hash("no account has this password")
        return self._decoy_hash

    async def _wrong_password(self, email: str, ip: str) -> AppError:
        return await wrong_password(self._deps.throttle, email, ip)

    async def _lock_owner(self, uow: UnitOfWork, raw: str) -> User | None:
        """The account a token belongs to, locked; None for an unknown token."""
        owner = await AuthTokenRepository(uow.session).owner_of(hash_token(raw))
        return None if owner is None else await UserRepository(uow.session).lock(owner)

    async def _end_sessions_and_links(self, uow: UnitOfWork, user: User) -> None:
        await end_sessions_and_links(uow, user, self._clock())

    async def _open_session(self, uow: UnitOfWork, user: User) -> TokenPair:
        return await open_session(uow, user, self._deps.signer, self._clock)

    async def _send_link(self, uow: UnitOfWork, user: User, kind: TokenKind) -> None:
        await send_link(uow, user, kind, self._deps.emails, self._deps.web_url, self._clock)

    async def _consume_link(self, uow: UnitOfWork, raw: str, kind: TokenKind) -> User:
        user = await self._lock_owner(uow, raw)
        try:
            await self._tokens(AuthTokenRepository(uow.session)).consume(raw, kind)
        except TokenRejected as exc:
            raise AppError("TOKEN_INVALID_OR_EXPIRED", f"Link {exc.reason}") from exc
        assert user is not None  # a token that was consumed has an owner
        return user


# Link kinds core sends itself -> template and page of the web (B3 2-4).
_MAILS = {
    TokenKind.VERIFY_EMAIL: (EmailTemplate.VERIFY_EMAIL, "verify-email"),
    TokenKind.RESET_PASSWORD: (EmailTemplate.RESET_PASSWORD, "reset-password"),
    TokenKind.SET_PASSWORD: (EmailTemplate.STAFF_INVITE, "set-password"),  # plan C9
}


async def send_link(
    uow: UnitOfWork,
    user: User,
    kind: TokenKind,
    emails: EmailQueue,
    web_url: str,
    clock: Callable[[], datetime],
) -> None:
    """A new one-time link of `kind`, mailed after the commit."""
    raw = await OneTimeTokenService(AuthTokenRepository(uow.session), clock).issue(user.id, kind)
    template, page = _MAILS[kind]
    to = user.email
    params: dict[str, Any] = {
        "name": user.full_name,
        "email": to,  # the sign-in address, so nobody guesses it from the greeting
        "link": f"{web_url.rstrip('/')}/{page}?token={raw}",
    }
    uow.after_commit(lambda: emails.enqueue(template, to, params))


async def wrong_password(throttle: LoginThrottle, email: str, ip: str) -> AppError:
    """Counts the failure for the account's e-mail (B1 UC02) and says how many tries are left."""
    await throttle.record_failure(email, ip)
    remaining = await throttle.attempts_remaining(email)
    return AppError(
        "INVALID_CREDENTIALS",
        "Wrong e-mail or password",
        extensions={"attempts_remaining": remaining},
    )


async def end_sessions_and_links(uow: UnitOfWork, user: User, now: datetime) -> None:
    """Every refresh token and password link of the account. Ended tokens are also expired, so
    replaying one later is not taken for reuse (plan C1 2.3)."""
    repo = AuthTokenRepository(uow.session)
    await repo.revoke_all_refresh(user.id, now)
    await repo.revoke_password_links(user.id, now)


async def open_session(
    uow: UnitOfWork, user: User, signer: TokenSigner, clock: Callable[[], datetime]
) -> TokenPair:
    """A new access token and refresh token; the caller holds the lock on the account."""
    refresh = await OneTimeTokenService(AuthTokenRepository(uow.session), clock).issue(
        user.id, TokenKind.REFRESH
    )
    return TokenPair(
        access_token=signer.sign_access(user),
        expires_in=int(ACCESS_TTL.total_seconds()),
        refresh_token=refresh,
        refresh_max_age=int(TOKEN_LIFETIMES[TokenKind.REFRESH].total_seconds()),
    )


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        role=Role(user.role),
        email_verified=user.email_verified_at is not None,
    )


def email_taken() -> AppError:
    return AppError("EMAIL_TAKEN", "This e-mail already has an account")
