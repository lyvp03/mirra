"""Account rules (B1 6-2, B4 users and auth_tokens, B5 6-2)."""

from __future__ import annotations

import re
from datetime import timedelta
from enum import StrEnum

MIN_PASSWORD_LENGTH = 8  # B1 6-2
MAX_PASSWORD_LENGTH = 128  # keeps hashing cheap (plan C1 2.5)

MAX_EMAIL_LENGTH = 255  # B4 users.email
# One plain address; the mail it receives proves it exists. Refused: characters that make a mail
# library read a list, a display name or a group, so a mail goes to exactly the stored address;
# control characters (Postgres cannot store NUL); and dots that join nothing.
_ATOM = r'[^@.\s,;:<>()\[\]\\"\x00-\x1f\x7f]+'
EMAIL_PATTERN = rf"^{_ATOM}(\.{_ATOM})*@{_ATOM}(\.{_ATOM})+$"


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"
    INVITED = "INVITED"


class TokenKind(StrEnum):
    REFRESH = "REFRESH"
    VERIFY_EMAIL = "VERIFY_EMAIL"
    RESET_PASSWORD = "RESET_PASSWORD"
    SET_PASSWORD = "SET_PASSWORD"


TOKEN_LIFETIMES: dict[TokenKind, timedelta] = {
    TokenKind.REFRESH: timedelta(days=7),
    TokenKind.VERIFY_EMAIL: timedelta(hours=24),
    TokenKind.RESET_PASSWORD: timedelta(minutes=30),
    TokenKind.SET_PASSWORD: timedelta(hours=24),
}


class EmailTemplate(StrEnum):
    VERIFY_EMAIL = "VERIFY_EMAIL"
    RESET_PASSWORD = "RESET_PASSWORD"
    STAFF_INVITE = "STAFF_INVITE"
    ORDER_PLACED = "ORDER_PLACED"
    ORDER_STATUS_CHANGED = "ORDER_STATUS_CHANGED"
    ORDER_CANCELLED = "ORDER_CANCELLED"
    ORDER_TRACKING_LINK = "ORDER_TRACKING_LINK"  # UC09 1a (ADR 0025 D2)
    LATE_PAYMENT = "LATE_PAYMENT"
    REFUNDED = "REFUNDED"


class PasswordPolicy:
    def is_strong_enough(self, password: str) -> bool:
        return len(password) >= MIN_PASSWORD_LENGTH


def normalise_email(email: str) -> str:
    """E-mails are stored in lower case (B4)."""
    return email.strip().lower()


def is_email(email: str) -> bool:
    return len(email) <= MAX_EMAIL_LENGTH and re.fullmatch(EMAIL_PATTERN, email) is not None


# --------------------------------------------------------------------------- administration (C9)

ADMINS_LOCK = 0x6D724144  # "mrAD": every staff write, one at a time (plan C9 rule 3)


class StaffRefusal(StrEnum):
    """`extensions.reason` of the VALIDATION_ERROR a refused staff change answers with (D4)."""

    SELF = "SELF"  # no one locks, unlocks or changes the role of their own account
    LAST_ADMIN = "LAST_ADMIN"  # at least one active Admin stays
    NOT_INVITED = "NOT_INVITED"  # only an invited account gets its link again (D5)


class StaffGuard:
    def check(
        self,
        *,
        actor_id: object,
        target_id: object,
        removes_admin: bool,
        active_admins: int,
    ) -> StaffRefusal | None:
        """`removes_admin`: the change takes an ACTIVE Admin away (a lock or a demotion);
        `active_admins` counts the active Admins before it, under the `admins` lock."""
        if actor_id == target_id:
            return StaffRefusal.SELF
        if removes_admin and active_admins <= 1:
            return StaffRefusal.LAST_ADMIN
        return None


def next_status_on_unlock(has_password: bool) -> UserStatus:
    """An account that never chose a password is invited again (D5)."""
    return UserStatus.ACTIVE if has_password else UserStatus.INVITED
