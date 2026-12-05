"""Account administration DTOs (B5 3-4; UC24, UC25; plan C9 section 2, D1-D10). Commands refuse
members they do not know."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from core_api.domain.accounts import UserStatus
from core_api.domain.orders import OrderStatus
from core_api.domain.roles import Role
from core_api.schemas.common import UtcDateTime
from core_api.schemas.identity import Email, FullName, Phone

LockReason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"),
]
StaffRole = Literal[Role.STAFF, Role.ADMIN]


class _Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- customers (UC24)


class CustomerLockCmd(_Command):
    reason: LockReason


class EmptyCmd(_Command):
    """`{}`: unlocking takes nothing."""


class CustomerRow(BaseModel):
    id: UUID
    email: str
    full_name: str
    phone: str | None
    status: UserStatus  # ACTIVE or LOCKED
    locked_reason: str | None
    email_verified: bool
    created_at: UtcDateTime
    order_count: int
    total_spent: int  # delivered orders, items and shipping
    last_order_at: UtcDateTime | None


class CustomerPage(BaseModel):
    items: list[CustomerRow]
    page: int
    page_size: int
    total: int


class RecentOrder(BaseModel):
    id: UUID
    code: str
    status: OrderStatus
    total: int
    created_at: UtcDateTime


class CustomerDetail(CustomerRow):
    recent_orders: list[RecentOrder]  # the last 10
    orders_by_status: dict[OrderStatus, int]


# --------------------------------------------------------------------------- staff (UC25)


class InviteCmd(_Command):
    email: Email
    full_name: FullName
    phone: Phone | None = None
    role: StaffRole


class StaffPatch(_Command):
    """Fields sent only; the e-mail is read-only (D7); a null phone clears it."""

    full_name: FullName | None = None
    phone: Phone | None = None
    role: StaffRole | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> StaffPatch:
        for name in ("full_name", "role"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class StaffLockCmd(_Command):
    reason: LockReason | None = None


class Invitation(BaseModel):
    expires_at: UtcDateTime
    expired: bool  # or used, or revoked


class StaffRow(BaseModel):
    id: UUID
    email: str
    full_name: str
    phone: str | None
    role: Role
    status: UserStatus
    locked_reason: str | None
    created_at: UtcDateTime
    is_self: bool
    invitation: Invitation | None  # INVITED accounts only


class StaffPage(BaseModel):
    items: list[StaffRow]
    page: int
    page_size: int
    total: int
