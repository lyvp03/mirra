"""Who may see an order and where its links point, shared by OrderService and PaymentService
(B6 3-3 `OrderAccessPolicy`; plan C5 rules 4, 6)."""

from __future__ import annotations

from datetime import datetime

from core_api.core.errors import AppError
from core_api.core.uow import UnitOfWork
from core_api.domain.orders import FINAL_STATUSES, OrderAccess, OrderAccessDenied, OrderAccessPolicy
from core_api.models.orders import Order
from core_api.repositories.identity import UserRepository
from core_api.repositories.orders import OrderRepository

_policy = OrderAccessPolicy()


async def owned_order(
    uow: UnitOfWork,
    code: str,
    access: OrderAccess,
    now: datetime,
    link_days: int,
    *,
    lock: bool = False,
) -> Order:
    """The order, once `OrderAccessPolicy` lets this caller see it. A missing order is
    UNAUTHENTICATED for an anonymous caller and NOT_FOUND for everyone else."""
    orders = OrderRepository(uow.session)
    order = await orders.get_by_code(code, for_update=lock)
    if order is None:
        if access.user_id is None and access.token is None:
            raise AppError("UNAUTHENTICATED", "Sign in or send the order token")
        raise AppError("NOT_FOUND", "No such order")
    closed_at = None
    if order.status in FINAL_STATUSES:
        closed_at = await orders.closed_at(order.id)
    try:
        _policy.check(order, access, closed_at, now, link_days)
    except OrderAccessDenied as exc:
        raise AppError(exc.code, exc.detail) from exc
    return order


async def buyer_email(uow: UnitOfWork, order: Order) -> str:
    if order.guest_email is not None:
        return order.guest_email
    account = await UserRepository(uow.session).get(order.user_id)
    if account is None:
        raise AppError("UNAUTHENTICATED", "The account no longer exists")
    return account.email


def order_link(web_url: str, order: Order, token: str | None) -> str:
    """Customer: `/account/orders/{code}`; guest: `/orders/{code}?token=…`, or without the
    token when the system writes the mail (the web then asks for a new link, ADR 0025 D2)."""
    base = web_url.rstrip("/")
    if order.user_id is not None:
        return f"{base}/account/orders/{order.code}"
    if token is None:
        return f"{base}/orders/{order.code}"
    return f"{base}/orders/{order.code}?token={token}"


def payment_link(web_url: str, order: Order, token: str | None) -> str:
    """S08, the payment screen of a VietQR order (plan C6 rule 11)."""
    base = web_url.rstrip("/")
    query = "" if token is None else f"?token={token}"
    return f"{base}/checkout/payment/{order.code}{query}"
