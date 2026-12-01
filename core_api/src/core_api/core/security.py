"""CurrentUser (B6 2) and access tokens: TokenSigner (B6 3-1), signed with RS256 (B5 2-1, 2-2).

core signs; core and ai_service verify. The JWKS publishes the current key and the previous
ones, so a key can be replaced without ending sessions. A key id is the RFC 7638 thumbprint of
the key, so it never has to be configured.
"""

from __future__ import annotations

import base64
import hashlib
import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from core_api.core.errors import AppError
from core_api.domain.roles import Role

ALGORITHM = "RS256"
ISSUER = "mirra-core"
AUDIENCE = ("mirra-core", "mirra-ai")  # B5 2-2
OWN_AUDIENCE = "mirra-core"
ACCESS_TTL = timedelta(minutes=15)  # B5 2-1
REQUIRED_CLAIMS = ["iss", "aud", "sub", "role", "email_verified", "iat", "exp", "jti"]


@dataclass(frozen=True)
class CurrentUser:
    """Built from the access token at the api layer and passed down to services."""

    id: UUID
    role: Role
    email_verified: bool


class Account(Protocol):  # what a token is made from: models.User
    id: UUID
    role: str
    email_verified_at: datetime | None


class TokenSigner(ABC):
    @abstractmethod
    def sign_access(self, user: Account) -> str: ...

    @abstractmethod
    def verify_access(self, token: str) -> CurrentUser:
        """AppError UNAUTHENTICATED unless the token is one of ours and still valid."""

    @abstractmethod
    def jwks(self) -> dict[str, Any]: ...


def key_id(key: rsa.RSAPublicKey) -> str:
    """RFC 7638 thumbprint."""
    jwk = RSAAlgorithm.to_jwk(key, as_dict=True)
    canonical = json.dumps(
        {name: jwk[name] for name in ("e", "kty", "n")}, separators=(",", ":"), sort_keys=True
    )
    digest = hashlib.sha256(canonical.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class Rs256Signer(TokenSigner):
    def __init__(
        self,
        private_key_pem: bytes,
        previous_public_keys_pem: Sequence[bytes] = (),
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        private = serialization.load_pem_private_key(private_key_pem, password=None)
        if not isinstance(private, rsa.RSAPrivateKey):
            raise TypeError("The signing key must be an RSA private key")
        previous = [serialization.load_pem_public_key(pem) for pem in previous_public_keys_pem]
        if not all(isinstance(key, rsa.RSAPublicKey) for key in previous):
            raise TypeError("Previous keys must be RSA public keys")
        self._private = private
        self._kid = key_id(private.public_key())
        self._public = {key_id(key): key for key in (private.public_key(), *previous)}
        self._clock = clock

    def sign_access(self, user: Account) -> str:
        now = self._clock()
        claims = {
            "iss": ISSUER,
            "aud": list(AUDIENCE),
            "sub": str(user.id),
            "role": str(user.role),
            "email_verified": user.email_verified_at is not None,
            "iat": int(now.timestamp()),
            "exp": int((now + ACCESS_TTL).timestamp()),
            "jti": str(uuid4()),
        }
        return jwt.encode(claims, self._private, algorithm=ALGORITHM, headers={"kid": self._kid})

    def verify_access(self, token: str) -> CurrentUser:
        try:
            header = jwt.get_unverified_header(token)
            key = self._public.get(str(header.get("kid")))
            if header.get("alg") != ALGORITHM or key is None:
                raise _unauthenticated("Unknown signing key or algorithm")
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=OWN_AUDIENCE,
                issuer=ISSUER,
                options={"require": REQUIRED_CLAIMS},
            )
            return CurrentUser(
                id=UUID(str(claims["sub"])),
                role=Role(claims["role"]),
                email_verified=claims["email_verified"] is True,
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise _unauthenticated(str(exc)) from exc

    def jwks(self) -> dict[str, Any]:
        keys = []
        for kid, key in self._public.items():
            jwk = RSAAlgorithm.to_jwk(key, as_dict=True)
            keys.append(jwk | {"kid": kid, "use": "sig", "alg": ALGORITHM})
        return {"keys": keys}


def _unauthenticated(detail: str) -> AppError:
    return AppError("UNAUTHENTICATED", detail, headers={"WWW-Authenticate": "Bearer"})
