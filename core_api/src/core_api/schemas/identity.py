"""Account DTOs (B5 3-1)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from core_api.domain.accounts import MAX_PASSWORD_LENGTH
from core_api.domain.roles import Role

# A shape check only; the verification mail proves the address. No NUL: Postgres cannot store it.
EMAIL_PATTERN = r"^[^@\s\x00]+@[^@\s\x00]+\.[^@\s\x00]+$"
PHONE_PATTERN = r"^\+?\d{9,14}$"

Email = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=255, pattern=EMAIL_PATTERN)
]
Password = Annotated[str, StringConstraints(max_length=MAX_PASSWORD_LENGTH, pattern=r"^[^\x00]*$")]
FullName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"),
]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=PHONE_PATTERN)]
RawToken = Annotated[str, Field(min_length=1, max_length=200)]


class RegisterCmd(BaseModel):
    full_name: FullName
    email: Email
    password: Password
    phone: Phone | None = None
    accept_terms: Literal[True]


class TokenIn(BaseModel):
    token: RawToken


class LoginIn(BaseModel):
    email: Email
    password: Password


class EmailIn(BaseModel):
    email: Email


class ResetPasswordIn(BaseModel):
    token: RawToken
    new_password: Password


class SetPasswordIn(BaseModel):
    token: RawToken
    password: Password


class UserOut(BaseModel):
    id: UUID
    email: str
    full_name: str
    phone: str | None
    role: Role
    email_verified: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int  # seconds
