"""Role (B6, B7 2-3): who is acting. Shared by the JWT layer and the assistant.

GUEST exists for the chat only (a guest session, B5 2-3); a core access token never carries it,
and core.security rejects a JWT whose role is GUEST.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    GUEST = "GUEST"
    CUSTOMER = "CUSTOMER"
    STAFF = "STAFF"
    ADMIN = "ADMIN"
