"""Development routes, mounted only with `ENV=dev` and `PAYMENT_GATEWAY=fake` (ADR 0026 D1):
pay a VietQR order as the fake payOS would, and run the expiry job at a chosen moment."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StringConstraints

from core_api.adapters.payments import FakePaymentGateway
from core_api.api.deps import get_order_service, get_payment_service
from core_api.core.errors import AppError
from core_api.domain.payments import PaymentOutcome
from core_api.repositories.orders import OrderRepository, PaymentRepository
from core_api.schemas.common import UtcDateTime
from core_api.services.orders import OrderService
from core_api.services.payments import PaymentService

router = APIRouter(prefix="/dev", tags=["dev"])
Orders = Annotated[OrderService, Depends(get_order_service)]
Payments = Annotated[PaymentService, Depends(get_payment_service)]
OrderCode = Annotated[str, StringConstraints(pattern=r"^\d{10}$")]


class PayIn(BaseModel):
    code: OrderCode
    amount: Annotated[int, Field(strict=True, gt=0)] | None = None  # default: the payment's
    reference: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None


class PayOut(BaseModel):
    outcome: PaymentOutcome
    reference: str


class ExpireIn(BaseModel):
    now: UtcDateTime | None = None


class ExpireOut(BaseModel):
    expired: int
    now: UtcDateTime


def _fake(request: Request) -> FakePaymentGateway:
    gateway = request.app.state.payment_service.gateway
    if not isinstance(gateway, FakePaymentGateway):
        raise AppError("FEATURE_DISABLED", "Only the fake gateway can be paid this way")
    return gateway


@router.post("/payos/pay")
async def pay(body: PayIn, request: Request, orders: Orders, payments: Payments) -> PayOut:
    """What a buyer's transfer does: the fake records it and its webhook is run at once."""
    gateway = _fake(request)
    amount = body.amount
    if amount is None:
        async with orders._deps.uow_factory() as uow:
            order = await OrderRepository(uow.session).get_by_code(body.code)
            payment = (
                None
                if order is None
                else (await PaymentRepository(uow.session).get_by_order(order.id))
            )
            if payment is None:
                raise AppError("NOT_FOUND", "No such order")
            amount = payment.amount  # read inside the unit of work
    reference = body.reference or f"DEV{datetime.now(UTC):%y%m%d%H%M%S%f}"
    webhook = await gateway.pay(int(body.code), amount, reference)
    return PayOut(outcome=await payments.handle_payos_webhook(webhook), reference=reference)


@router.post("/orders/expire")
async def expire(body: ExpireIn, request: Request, orders: Orders) -> ExpireOut:
    """`OrderExpiryJob.run()` as if it were `now` (UC29, B9 D3)."""
    _fake(request)
    now = body.now or datetime.now(UTC)
    return ExpireOut(expired=await orders.expire_unpaid(now), now=now)
