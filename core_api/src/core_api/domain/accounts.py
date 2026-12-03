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
