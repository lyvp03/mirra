"""/orders/{code}/payment, its SSE stream and the payOS webhook (B5 3-2, 5-1, 6-1; UC08; plan C6
section 2; ADR 0026)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from core_api.api.deps import OptionalUser, get_payment_service
from core_api.api.orders import Code, OrderToken, _access, _buyer_only
from core_api.api.sse import event_stream
from core_api.core.errors import AppError
from core_api.schemas.orders import PaymentOut
from core_api.services.payments import PaymentService

router = APIRouter(tags=["payments"])
Payments = Annotated[PaymentService, Depends(get_payment_service)]
MAX_WEBHOOK_BYTES = 64 * 1024


@router.get("/orders/{code}/payment")
async def get_payment(
    code: Code, user: OptionalUser, payments: Payments, order_token: OrderToken = None
) -> PaymentOut:
    _buyer_only(user)
    return await payments.get(code, _access(user, order_token))


@router.get("/orders/{code}/payment/stream")
async def payment_stream(
    code: Code, user: OptionalUser, payments: Payments, order_token: OrderToken = None
) -> StreamingResponse:
    """`event: payment.status` frames; opened with `fetch` and headers, never a token in the
    URL (ADR 0026)."""
    _buyer_only(user)
    return await event_stream(payments.stream(code, _access(user, order_token)))


@router.post("/payments/payos/webhook")
async def payos_webhook(request: Request, payments: Payments) -> JSONResponse:
    """The signature is the authentication (B5 2-5; D8). 200 `{"success": true}` for everything
    handled or acked; `INVALID_SIGNATURE` 400; an amount mismatch is `VALIDATION_ERROR` (D7)."""
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise AppError("VALIDATION_ERROR", "The webhook body is too large")
    outcome = await payments.handle_payos_webhook(body)
    return JSONResponse({"success": True, "outcome": outcome.value}, media_type="application/json")
