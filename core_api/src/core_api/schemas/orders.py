"""Checkout and order DTOs (B5 3-2, 5-1; plan C5 section 2; ADR 0025 D5). Money is an integer in
VND; times are UTC with a Z."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from core_api.domain.orders import OrderStatus, PaymentMethod, PaymentStatus
from core_api.schemas.cart import CartLineOut, Quantity
from core_api.schemas.common import UtcDateTime
from core_api.schemas.identity import Email, FullName, Phone, Street, WardCode
from core_api.schemas.reviews import LineReview

MAX_LINES = 50
Reason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"),
]


class LineIn(BaseModel):
    variant_id: UUID
    quantity: Quantity


def _distinct(lines: list[LineIn]) -> list[LineIn]:
    if len({line.variant_id for line in lines}) != len(lines):
        raise ValueError("a variant appears once; sum its quantity")
    return lines


Lines = Annotated[
    list[LineIn], Field(min_length=1, max_length=MAX_LINES), AfterValidator(_distinct)
]


class QuoteIn(BaseModel):
    """POST /checkout/quote (UC07.1, UC07.2). Without a ward the fee is unknown."""

    lines: Lines
    ward_code: WardCode | None = None


class AddressIn(BaseModel):
    """The receiver, copied into the order (ADR 0025 D9)."""

    receiver_name: FullName
    receiver_phone: Phone
    ward_code: WardCode
    street: Street


class PlaceOrderIn(BaseModel):
    """POST /orders (B5 5-1)."""

    lines: Lines
    address: AddressIn
    guest_email: Email | None = None  # guests only
    payment_method: PaymentMethod
    expected_total: Annotated[int, Field(strict=True, ge=0)]


class ShippingOut(BaseModel):
    fee: int
    distance_km: float
    free: bool


class QuoteProblem(BaseModel):
    variant_id: UUID
    code: str  # NOT_FOUND, PRODUCT_UNAVAILABLE or OUT_OF_STOCK
    available: int | None = None  # the stock, for OUT_OF_STOCK


class QuoteOut(BaseModel):
    lines: list[CartLineOut]  # the variants found, quantity as asked
    subtotal: int  # purchasable lines only
    weight_g: int
    shipping: ShippingOut | None  # None without a ward
    total: int | None
    problems: list[QuoteProblem]  # shown, never a 409 (UC07.1)


class PlacedOrderInfo(BaseModel):
    id: UUID
    code: str
    status: OrderStatus
    subtotal: int
    shipping_fee: int
    total: int
    created_at: UtcDateTime


class PaymentBrief(BaseModel):
    method: PaymentMethod
    status: PaymentStatus


class AccountOut(BaseModel):
    """The bank account behind the QR (S08)."""

    bin: str
    account_number: str
    account_name: str


class PaymentStarted(PaymentBrief):
    """`PlacedOrder.payment` (ADR 0026): the VietQR link fields are null for COD, and null with
    `link_error` when payOS could not be reached (D3)."""

    amount: int
    qr_code: str | None = None
    checkout_url: str | None = None
    expires_at: UtcDateTime | None = None
    account: AccountOut | None = None
    link_error: Literal["PAYMENT_GATEWAY_ERROR"] | None = None


class PaymentOut(PaymentStarted):
    """GET /orders/{code}/payment (S08)."""

    paid_at: UtcDateTime | None
    order_status: OrderStatus
    deadline_minutes: int  # order.payment_timeout_minutes (B5 7-2)


class PlacedOrderOut(BaseModel):
    order: PlacedOrderInfo
    payment: PaymentStarted
    order_token: str | None  # once, to the guest; a Customer gets null


class OrderSummary(BaseModel):
    id: UUID
    code: str
    status: OrderStatus
    created_at: UtcDateTime
    subtotal: int
    total: int
    item_count: int  # units across the lines
    thumbnail_url: str | None  # the first line's photo
    payment: PaymentBrief
    tracking_no: str | None


class OrderPage(BaseModel):
    items: list[OrderSummary]
    page: int
    page_size: int
    total: int


class OrderItemOut(BaseModel):
    variant_id: UUID
    product_slug: str
    product_name: str  # as bought (B4 6-2)
    color: str
    size: str
    unit_price: int
    quantity: int
    thumbnail_url: str | None
    review: LineReview | None  # the buyer's review of this line (UC11; plan C9)


class OrderPaymentOut(PaymentBrief):
    """The payment inside `OrderDetail` (ADR 0025 D5; read by ai_service)."""

    amount: int
    paid_at: UtcDateTime | None


class HistoryOut(BaseModel):
    status: OrderStatus
    created_at: UtcDateTime
    note: str | None


class OrderDetail(OrderSummary):
    items: list[OrderItemOut]
    shipping_fee: int
    receiver_name: str
    receiver_phone: str
    street: str
    ward_code: str
    ward_name: str
    province_name: str
    payment: OrderPaymentOut
    history: list[HistoryOut]
    can_cancel: bool  # UC10: the buyer may still cancel


class CancelIn(BaseModel):
    """POST /orders/{code}/cancel (UC10; ADR 0025 D7)."""

    reason: Reason


class TrackingLinkIn(BaseModel):
    """POST /orders/{code}/tracking-link (UC09 1a; ADR 0025 D2)."""

    email: Email
