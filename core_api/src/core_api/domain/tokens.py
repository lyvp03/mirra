"""OneTimeTokenService (B6 3-1 <<domain>>): every token kept in `auth_tokens`.

A random string goes to the user; only its SHA-256 is stored. The store is a protocol, so this
stays free of the database.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from core_api.domain.accounts import TOKEN_LIFETIMES, TokenKind

TOKEN_BYTES = 32


class StoredToken(Protocol):
    user_id: UUID
    kind: str
    expires_at: datetime
    used_at: datetime | None


class TokenStore(Protocol):  # implemented by AuthTokenRepository
    async def add_token(
        self, user_id: UUID, kind: TokenKind, token_hash: str, expires_at: datetime
    ) -> None: ...

    async def get_by_hash(self, token_hash: str) -> StoredToken | None:
        """Locks the row, so a token can be consumed once."""
        ...


class TokenRejection(StrEnum):
    UNKNOWN = "UNKNOWN"  # no such token of this kind
    EXPIRED = "EXPIRED"
    USED = "USED"  # used once already and not expired


class TokenRejected(Exception):
    def __init__(self, reason: TokenRejection, user_id: UUID | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.user_id = user_id


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class OneTimeTokenService:
    def __init__(
        self, store: TokenStore, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store = store
        self._clock = clock

    async def issue(self, user_id: UUID, kind: TokenKind) -> str:
        raw = secrets.token_urlsafe(TOKEN_BYTES)
        expires_at = self._clock() + TOKEN_LIFETIMES[kind]
        await self._store.add_token(user_id, kind, hash_token(raw), expires_at)
        return raw

    async def consume(self, raw: str, kind: TokenKind) -> StoredToken:
        """Check kind, expiry and `used_at`, then mark the token used."""
        token = await self._store.get_by_hash(hash_token(raw))
        if token is None or token.kind != kind:
            raise TokenRejected(TokenRejection.UNKNOWN)
        now = self._clock()
        if token.expires_at <= now:
            raise TokenRejected(TokenRejection.EXPIRED, token.user_id)
        if token.used_at is not None:
            raise TokenRejected(TokenRejection.USED, token.user_id)
        token.used_at = now
        return token
