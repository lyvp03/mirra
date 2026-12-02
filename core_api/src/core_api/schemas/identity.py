"""Account DTOs (B5 3-1)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from core_api.domain.accounts import EMAIL_PATTERN, MAX_EMAIL_LENGTH, MAX_PASSWORD_LENGTH
from core_api.domain.roles import Role

PHONE_PATTERN = r"^\+?\d{9,14}$"

Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=MAX_EMAIL_LENGTH, pattern=EMAIL_PATTERN),
]
Password = Annotated[str, StringConstraints(max_length=MAX_PASSWORD_LENGTH, pattern=r"^[^\x00]*$")]
FullName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"),
]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=PHONE_PATTERN)]
RawToken = Annotated[str, Field(min_length=1, max_length=200)]
Street = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"),
]
ProvinceCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5)]
WardCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]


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


class UpdateMeCmd(BaseModel):
    """PATCH /me (UC04.1): fields sent only, with the rules of registration. A null phone clears
    it; the name cannot be cleared; the e-mail cannot be changed."""

    full_name: FullName | None = None
    phone: Phone | None = None

    @model_validator(mode="after")
    def _name_is_never_cleared(self) -> UpdateMeCmd:
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be empty")
        return self


class ChangePasswordIn(BaseModel):
    current_password: Password
    new_password: Password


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


class AddressCmd(BaseModel):
    """POST /me/addresses (UC04.2)."""

    receiver_name: FullName
    phone: Phone
    province_code: ProvinceCode
    ward_code: WardCode
    street: Street
    is_default: bool = False


class AddressPatchCmd(BaseModel):
    """PATCH /me/addresses/{id}: fields sent only; the province and the ward travel together."""

    receiver_name: FullName | None = None
    phone: Phone | None = None
    province_code: ProvinceCode | None = None
    ward_code: WardCode | None = None
    street: Street | None = None
    is_default: bool | None = None

    @model_validator(mode="after")
    def _sent_fields_have_values(self) -> AddressPatchCmd:
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        if ("province_code" in self.model_fields_set) != ("ward_code" in self.model_fields_set):
            raise ValueError("province_code and ward_code are changed together")
        return self


class AddressOut(BaseModel):
    id: UUID
    receiver_name: str
    phone: str
    province_code: str
    province_name: str
    ward_code: str
    ward_name: str
    street: str
    is_default: bool


class AddressList(BaseModel):
    items: list[AddressOut]
