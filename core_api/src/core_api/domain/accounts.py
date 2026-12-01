"""Account rules (B1 6-2, B4 users and auth_tokens, B5 6-2)."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

MIN_PASSWORD_LENGTH = 8  # B1 6-2
MAX_PASSWORD_LENGTH = 128  # keeps hashing cheap (plan C1 2.5)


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
    LATE_PAYMENT = "LATE_PAYMENT"
    REFUNDED = "REFUNDED"


class PasswordPolicy:
    def is_strong_enough(self, password: str) -> bool:
        return len(password) >= MIN_PASSWORD_LENGTH


def normalise_email(email: str) -> str:
    """E-mails are stored in lower case (B4)."""
    return email.strip().lower()
