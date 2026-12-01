"""CurrentUser (B6 2): who is acting. Signing and checking access tokens arrive with the sign-in
endpoints (roadmap C1)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from core_api.domain.roles import Role


@dataclass(frozen=True)
class CurrentUser:
    """Built from the access token at the api layer and passed down to services."""

    id: UUID
    role: Role
    email_verified: bool
