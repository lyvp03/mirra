"""Order rules (B6 3-3 <<domain>>): statuses and their transitions (B6 3-3-1), who may see an order
(BR12, B5 2-3) and the 10-digit order code (B5 8-2).

Pure: `OrderService` runs the side effects in its transaction and answers an `OrderError` with
`AppError(error.code)` (B5 7-1).
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from core_api.domain.cart import CartLine
from core_api.domain.roles import Role


class OrderStatus(StrEnum):
    """The 8 statuses of B2 8-1, as B4 `orders.status` spells them."""

    AWAITING_PAYMENT = "AWAITING_PAYMENT"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    SHIPPING = "SHIPPING"
    DELIVERED = "DELIVERED"
    DELIVERY_FAILED = "DELIVERY_FAILED"
    RETURNED = "RETURNED"
    CANCELLED = "CANCELLED"


# Once here, nothing moves the order on and the guest link starts to expire (B6 3-3).
FINAL_STATUSES = frozenset({OrderStatus.DELIVERED, OrderStatus.RETURNED, OrderStatus.CANCELLED})


class PaymentMethod(StrEnum):
    COD = "COD"
    VIETQR = "VIETQR"


class PaymentStatus(StrEnum):
    UNPAID = "UNPAID"
    PAID = "PAID"
    REFUND_REQUIRED = "REFUND_REQUIRED"
    REFUNDED = "REFUNDED"


class ActorKind(StrEnum):
    """Who asks for a transition (B6 3-3-1 column "Ai")."""

    BUYER = "BUYER"  # the Customer who owns the order, or the guest with its token
    STAFF = "STAFF"
    ADMIN = "ADMIN"
    SYSTEM = "SYSTEM"  # payOS webhook, payment expiry (UC08, UC29)


class StaffAction(StrEnum):
    """The staff routes of B5 3-3 (`POST /admin/orders/{id}/{action}`); `OrderService.
    staff_transition` maps each to its target status (B6 8)."""

    CONFIRM = "confirm"
    SHIP = "ship"
    DELIVER = "deliver"
    CANCEL = "cancel"
    DELIVERY_FAILED = "delivery-failed"
    RETURN = "return"


STAFF_TARGETS: dict[StaffAction, OrderStatus] = {
    StaffAction.CONFIRM: OrderStatus.CONFIRMED,
    StaffAction.SHIP: OrderStatus.SHIPPING,
    StaffAction.DELIVER: OrderStatus.DELIVERED,
    StaffAction.CANCEL: OrderStatus.CANCELLED,
    StaffAction.DELIVERY_FAILED: OrderStatus.DELIVERY_FAILED,
    StaffAction.RETURN: OrderStatus.RETURNED,
}

# What the buyer reads on S18 and in the ORDER_STATUS_CHANGED mail (Vietnamese on purpose).
STATUS_LABELS: dict[OrderStatus, str] = {
    OrderStatus.AWAITING_PAYMENT: "Chờ thanh toán",
    OrderStatus.AWAITING_CONFIRMATION: "Chờ xác nhận",
    OrderStatus.CONFIRMED: "Đã xác nhận",
    OrderStatus.SHIPPING: "Đang giao",
    OrderStatus.DELIVERED: "Đã giao",
    OrderStatus.DELIVERY_FAILED: "Giao thất bại",
    OrderStatus.RETURNED: "Đã hoàn hàng",
    OrderStatus.CANCELLED: "Đã hủy",
}

# B4 has no column for BR13's phone call: the CONFIRMED history row says so in its note.
NOTE_PHONE_CHECKED = "Đã gọi xác nhận khách"


@dataclass(frozen=True)
class OrderFilter:
    """`GET /admin/orders` (B5 3-3; UC20.1; plan C7): status, payment status and method, a range
    of Vietnam days on `created_at`, and `q`: the code or the phone by prefix, the buyer's
    e-mail exactly."""

    status: OrderStatus | None = None
    payment_status: PaymentStatus | None = None
    payment_method: PaymentMethod | None = None
    date_from: date | None = None
    date_to: date | None = None
    q: str = ""


class SideEffect(StrEnum):
    """What `OrderService` does in the same transaction (B6 3-3-1 column "Hành động phụ")."""

    TAKE_STOCK = "TAKE_STOCK"
    CREATE_PAYMENT = "CREATE_PAYMENT"
    EMAIL_ORDER_PLACED = "EMAIL_ORDER_PLACED"
    MARK_PAID = "MARK_PAID"
    NOTIFY_PAYMENT = "NOTIFY_PAYMENT"  # SSE (C6)
    GIVE_BACK_STOCK = "GIVE_BACK_STOCK"  # ledger reason ORDER_CANCELLED
    GIVE_BACK_STOCK_RETURNED = "GIVE_BACK_STOCK_RETURNED"  # ledger reason RETURNED
    REQUIRE_PHONE_CHECK = "REQUIRE_PHONE_CHECK"  # guest COD (BR13, C7)
    REFUND_REQUIRED_IF_PAID = "REFUND_REQUIRED_IF_PAID"
    SAVE_TRACKING_NO = "SAVE_TRACKING_NO"
    COD_PAID = "COD_PAID"
    RETAKE_STOCK_OR_REFUND = "RETAKE_STOCK_OR_REFUND"  # late payment (C6)


class OrderError(Exception):
    """A rule refused; `code` is the B5 7-1 code the service answers with."""

    code: str = ""

    def __init__(self, detail: str = "") -> None:
        super().__init__(f"{self.code}: {detail}" if detail else self.code)
        self.detail = detail


class InvalidTransition(OrderError):
    code = "INVALID_TRANSITION"


class CannotCancel(OrderError):
    code = "CANNOT_CANCEL"


class OrderAccessDenied(OrderError):
    """UNAUTHENTICATED, NOT_FOUND, FORBIDDEN or ORDER_TOKEN_EXPIRED (plan C5 rule 6)."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(detail)


# --------------------------------------------------------------------------- state machine


@dataclass(frozen=True)
class Rule:
    actors: frozenset[ActorKind]
    effects: tuple[SideEffect, ...]


def _rule(*actors: ActorKind, effects: tuple[SideEffect, ...] = ()) -> Rule:
    return Rule(frozenset(actors), effects)


_S = OrderStatus
_A = ActorKind
_E = SideEffect

# Exactly the table of B6 3-3-1. "(new)" is the pair from None, so `place` uses the table too
# (plan C5 section 4).
TRANSITIONS: dict[tuple[OrderStatus | None, OrderStatus], Rule] = {
    (None, _S.AWAITING_PAYMENT): _rule(
        _A.BUYER, effects=(_E.TAKE_STOCK, _E.CREATE_PAYMENT, _E.EMAIL_ORDER_PLACED)
    ),
    (None, _S.AWAITING_CONFIRMATION): _rule(
        _A.BUYER, effects=(_E.TAKE_STOCK, _E.CREATE_PAYMENT, _E.EMAIL_ORDER_PLACED)
    ),
    (_S.AWAITING_PAYMENT, _S.AWAITING_CONFIRMATION): _rule(
        _A.SYSTEM, effects=(_E.MARK_PAID, _E.NOTIFY_PAYMENT)
    ),
    (_S.AWAITING_PAYMENT, _S.CANCELLED): _rule(_A.BUYER, _A.SYSTEM, effects=(_E.GIVE_BACK_STOCK,)),
    (_S.AWAITING_CONFIRMATION, _S.CONFIRMED): _rule(
        _A.STAFF, _A.ADMIN, effects=(_E.REQUIRE_PHONE_CHECK,)
    ),
    (_S.AWAITING_CONFIRMATION, _S.CANCELLED): _rule(
        _A.BUYER,
        _A.STAFF,
        _A.ADMIN,
        effects=(_E.GIVE_BACK_STOCK, _E.REFUND_REQUIRED_IF_PAID),
    ),
    (_S.CONFIRMED, _S.SHIPPING): _rule(_A.STAFF, _A.ADMIN, effects=(_E.SAVE_TRACKING_NO,)),
    (_S.CONFIRMED, _S.CANCELLED): _rule(
        _A.ADMIN, effects=(_E.GIVE_BACK_STOCK, _E.REFUND_REQUIRED_IF_PAID)
    ),
    (_S.SHIPPING, _S.DELIVERED): _rule(_A.STAFF, _A.ADMIN, effects=(_E.COD_PAID,)),
    # No stock back: the goods are on the road; their return is a stock adjustment (B6 8).
    (_S.SHIPPING, _S.CANCELLED): _rule(_A.ADMIN, effects=(_E.REFUND_REQUIRED_IF_PAID,)),
    (_S.SHIPPING, _S.DELIVERY_FAILED): _rule(_A.STAFF, _A.ADMIN),  # the reason goes in the note
    (_S.DELIVERY_FAILED, _S.RETURNED): _rule(
        _A.STAFF, _A.ADMIN, effects=(_E.GIVE_BACK_STOCK_RETURNED, _E.REFUND_REQUIRED_IF_PAID)
    ),
    (_S.CANCELLED, _S.AWAITING_CONFIRMATION): _rule(
        _A.SYSTEM, effects=(_E.RETAKE_STOCK_OR_REFUND,)
    ),
}


class OrderStateMachine:
    """A lookup in TRANSITIONS (B6 6-2: a table, not code per status)."""

    TRANSITIONS = TRANSITIONS

    def can(self, status: OrderStatus | None, to: OrderStatus, actor: ActorKind) -> bool:
        rule = TRANSITIONS.get((status, to))
        return rule is not None and actor in rule.actors

    def transition(
        self, status: OrderStatus | None, to: OrderStatus, actor: ActorKind
    ) -> list[SideEffect]:
        """The side effects to run, in order. A buyer who may not cancel gets CANNOT_CANCEL
        (UC10 1a); every other refused pair is INVALID_TRANSITION."""
        if not self.can(status, to, actor):
            detail = f"{status} -> {to} by {actor}"
            if actor is ActorKind.BUYER and to is OrderStatus.CANCELLED:
                raise CannotCancel(detail)
            raise InvalidTransition(detail)
        return list(TRANSITIONS[(status, to)].effects)


# --------------------------------------------------------------------------- order code

CODE_LENGTH = 10  # B5 8-2: payOS wants an integer orderCode
SEQUENCE_MODULUS = 10_000  # four digits a day (plan C5 rule 7)
VIETNAM = timezone(timedelta(hours=7))  # no daylight saving time


class OrderCodeGenerator:
    """`yymmdd` of the Vietnam day + 4 digits of the sequence. Pure: the repository fetches
    `nextval('core.order_code_seq')`, this class only formats it (plan C5 rule 7)."""

    def next(self, day: date, sequence: int) -> str:
        if sequence < 0:
            raise ValueError("the order sequence never goes below zero")
        return f"{day:%y%m%d}{sequence % SEQUENCE_MODULUS:04d}"

    @staticmethod
    def day_of(now: datetime) -> date:
        """The Vietnam calendar day of an aware instant."""
        if now.tzinfo is None:
            raise ValueError("an aware datetime is needed")
        return now.astimezone(VIETNAM).date()


# --------------------------------------------------------------------------- access (BR12)


@dataclass(frozen=True)
class Buyer:
    """Who places the order: a Customer (`user_id`; the e-mail is the account's) or a guest
    (`user_id` None, `email` given)."""

    user_id: UUID | None
    email: str | None = None


@dataclass(frozen=True)
class OrderAccess:
    """Who asks for an order: a signed-in user (B5 2-2) or a guest's `X-Order-Token` (B5 2-3).
    A guest has neither `user_id` nor `role`."""

    user_id: UUID | None = None
    role: Role | None = None
    token: str | None = None


@dataclass(frozen=True)
class ShippingAddress:
    """The receiver, copied into the order (B4 6-2: a snapshot, not a link to the book)."""

    receiver_name: str
    receiver_phone: str
    ward_code: str
    street: str


@dataclass(frozen=True)
class QuoteCmd:
    lines: tuple[CartLine, ...]
    ward_code: str | None = None  # without it the fee is unknown (S07 "—")


@dataclass(frozen=True)
class PlaceOrderCmd:
    lines: tuple[CartLine, ...]
    address: ShippingAddress
    payment_method: PaymentMethod
    expected_total: int  # PRICE_CHANGED when the server disagrees (B5 5-1)
    guest_email: str | None = None


class OrderOwnership(Protocol):  # the columns of `orders` the policy reads
    user_id: UUID | None
    guest_token_hash: str | None


def token_hash(token: str) -> str:
    """SHA-256 hex of a guest token: what `orders.guest_token_hash` holds (plan C5 rule 4)."""
    return hashlib.sha256(token.encode()).hexdigest()


class OrderAccessPolicy:
    """BR12 (B6 3-3, plan C5 rule 6): a Customer must own the order; Staff and Admin have no
    business on `/orders*`; a guest's token must match the hash and, once the order is closed,
    be younger than `order.guest_link_days` counted from `closed_at`."""

    def check(
        self,
        order: OrderOwnership,
        access: OrderAccess,
        closed_at: datetime | None,
        now: datetime,
        link_days: int,
    ) -> None:
        if access.user_id is not None:
            if access.role is not Role.CUSTOMER:
                raise OrderAccessDenied("FORBIDDEN", "only customers read their orders")
            if order.user_id != access.user_id:
                raise OrderAccessDenied("NOT_FOUND", "not the owner")
            return
        if access.token is None:
            raise OrderAccessDenied("UNAUTHENTICATED", "no user and no order token")
        if order.guest_token_hash is None or not hmac.compare_digest(
            token_hash(access.token), order.guest_token_hash
        ):
            raise OrderAccessDenied("NOT_FOUND", "wrong order token")
        if self.link_expired(closed_at, now, link_days):
            raise OrderAccessDenied("ORDER_TOKEN_EXPIRED", f"closed on {closed_at}")

    @staticmethod
    def link_expired(closed_at: datetime | None, now: datetime, link_days: int) -> bool:
        """The guest link lives `link_days` from the moment the order closed (B5 2-3)."""
        return closed_at is not None and now >= closed_at + timedelta(days=link_days)
