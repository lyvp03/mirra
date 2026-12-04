"""Staff and Admin DTOs for orders, refunds and inventory (B5 3-3, 3-4; UC19, UC20, UC23). The
order shapes extend the customer's (ADR 0025 D5) with what the fake core of ai_service already
serves: `receiver_name`, `receiver_phone`, `email`, `is_guest`, `phone_call_checked`."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from core_api.domain.inventory import LedgerReason
from core_api.domain.orders import OrderStatus, PaymentMethod, PaymentStatus, StaffAction
from core_api.domain.roles import Role
from core_api.schemas.common import UtcDateTime
from core_api.schemas.orders import OrderDetail, OrderPaymentOut, OrderSummary, Reason

TrackingNo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00]*$"),
]
Note = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"),
]
Ref = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"),
]


# --------------------------------------------------------------------------- orders (UC20, UC23.1)


class TransitionCmd(BaseModel):
    """`POST /admin/orders/{id}/{action}` (B6 `TransitionCmd`): what each action may need."""

    tracking_no: TrackingNo | None = None  # ship
    reason: Reason | None = None  # cancel, delivery-failed
    phone_call_checked: bool = False  # confirm of a guest's COD order (BR13)


class AdminOrderSummary(OrderSummary):
    receiver_name: str
    receiver_phone: str
    email: str  # the guest's, or the account's
    is_guest: bool
    phone_call_checked: bool  # BR13: recorded on the CONFIRMED history row


class AdminOrderPage(BaseModel):
    items: list[AdminOrderSummary]
    page: int
    page_size: int
    total: int


class AdminPaymentOut(OrderPaymentOut):
    id: UUID
    gateway_ref: str | None
    txn_id: str | None
    refund_txn_ref: str | None
    refunded_at: UtcDateTime | None


class AdminActor(BaseModel):
    id: UUID
    full_name: str
    role: Role


class AdminHistoryOut(BaseModel):
    status: OrderStatus
    created_at: UtcDateTime
    note: str | None
    actor: AdminActor | None  # None: the buyer as a guest, or the system


class AdminOrderDetail(OrderDetail):
    receiver_name: str
    receiver_phone: str
    email: str
    is_guest: bool
    phone_call_checked: bool
    payment: AdminPaymentOut
    history: list[AdminHistoryOut]
    actions: list[StaffAction]  # what the caller's role may do next (B6 3-3-1)


# --------------------------------------------------------------------------- refunds (UC23.2)


class RefundCmd(BaseModel):
    """`POST /admin/payments/{id}/refund` (B5 3-4): the transfer made outside the system."""

    refund_txn_ref: Ref
    note: Note | None = None


class RefundRow(BaseModel):
    payment_id: UUID
    order_id: UUID
    order_code: str
    method: PaymentMethod
    status: PaymentStatus
    amount: int
    paid_at: UtcDateTime | None
    email: str
    receiver_name: str
    order_status: OrderStatus
    refund_txn_ref: str | None
    refunded_at: UtcDateTime | None


class RefundPage(BaseModel):
    items: list[RefundRow]
    page: int
    page_size: int
    total: int


# --------------------------------------------------------------------------- inventory (UC19)


class StockFilter(BaseModel):
    low_stock: bool = False
    q: str = Field("", max_length=100)
    category: str | None = Field(None, max_length=120)  # slug


class AdjustCmd(BaseModel):
    """`POST /admin/inventory/adjustments` (B5 3-3; UC19.2; plan C7): a receipt adds, an
    adjustment moves either way and says why."""

    variant_id: UUID
    delta: Annotated[int, Field(strict=True, ge=-100_000, le=100_000)]
    reason: Literal[LedgerReason.RECEIVE, LedgerReason.ADJUST]
    note: Note | None = None

    @model_validator(mode="after")
    def _rules(self) -> AdjustCmd:
        if self.delta == 0:
            raise ValueError("delta changes the stock")
        if self.reason == LedgerReason.RECEIVE and self.delta < 0:
            raise ValueError("a receipt adds stock; use ADJUST to take some away")
        if self.reason == LedgerReason.ADJUST and self.note is None:
            raise ValueError("an adjustment says why (note)")
        return self


class StockRow(BaseModel):
    variant_id: UUID
    sku: str
    product_name: str
    color: str
    size: str
    stock: int
    product_id: UUID
    product_slug: str
    low_stock: bool  # at or below `inventory.low_stock_threshold`
    product_status: str  # HIDDEN or PUBLISHED


class StockPage(BaseModel):
    items: list[StockRow]
    page: int
    page_size: int
    total: int


class LedgerActor(BaseModel):
    id: UUID
    full_name: str


class LedgerRow(BaseModel):
    id: UUID
    created_at: UtcDateTime
    variant_id: UUID
    sku: str
    delta: int
    reason: LedgerReason
    order_id: UUID | None
    order_code: str | None
    actor: LedgerActor | None
    note: str | None


class LedgerPage(BaseModel):
    items: list[LedgerRow]
    page: int
    page_size: int
    total: int
