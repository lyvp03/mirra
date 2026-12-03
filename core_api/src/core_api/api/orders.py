"""/checkout/quote and /orders (B5 3-2, 5-1; UC07, UC09, UC10; plan C5 section 2; ADR 0025).

Public routes take a Customer's token or none; Staff and Admin are refused (D10). A guest proves
ownership with `X-Order-Token` (B5 2-3) and, when placing or asking for a link, runs under the
sign-in rate limit (D11).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status

from core_api.api.deps import (
    OptionalUser,
    get_order_service,
    limit_sign_in,
    require_role,
)
from core_api.core.errors import AppError, FieldError
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.accounts import normalise_email
from core_api.domain.cart import CartLine
from core_api.domain.orders import Buyer, OrderAccess, OrderStatus, PlaceOrderCmd, QuoteCmd
from core_api.domain.orders import ShippingAddress as Address
from core_api.domain.roles import Role
from core_api.schemas.orders import (
    CancelIn,
    LineIn,
    OrderDetail,
    OrderPage,
    PlacedOrderOut,
    PlaceOrderIn,
    QuoteIn,
    QuoteOut,
    TrackingLinkIn,
)
from core_api.services.orders import OrderService

checkout = APIRouter(prefix="/checkout", tags=["orders"])
router = APIRouter(prefix="/orders", tags=["orders"])
Orders = Annotated[OrderService, Depends(get_order_service)]
Customer = Annotated[CurrentUser, Depends(require_role(Role.CUSTOMER))]
OrderToken = Annotated[str | None, Header(alias="X-Order-Token", max_length=200)]
Code = Annotated[str, Path(min_length=1, max_length=12)]


def _buyer_only(user: CurrentUser | None) -> None:
    if user is not None and user.role is not Role.CUSTOMER:
        raise AppError("FORBIDDEN", "Staff and Admin do not shop here")  # D10


def _lines(lines: list[LineIn]) -> tuple[CartLine, ...]:
    return tuple(CartLine(line.variant_id, line.quantity) for line in lines)


def _access(user: CurrentUser | None, token: str | None) -> OrderAccess:
    if user is None:
        return OrderAccess(token=token)
    return OrderAccess(user.id, user.role, token)


@checkout.post("/quote")
async def quote(body: QuoteIn, user: OptionalUser, orders: Orders) -> QuoteOut:
    _buyer_only(user)
    return await orders.quote(QuoteCmd(_lines(body.lines), body.ward_code))


@router.post("", status_code=status.HTTP_201_CREATED)
async def place_order(
    request: Request,
    body: PlaceOrderIn,
    user: OptionalUser,
    orders: Orders,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],  # required (D12)
) -> PlacedOrderOut:
    _buyer_only(user)
    if user is None:
        await limit_sign_in(request)  # D11
        if body.guest_email is None:
            raise AppError(
                "VALIDATION_ERROR", errors=[FieldError("guest_email", "needed for a guest")]
            )
        buyer = Buyer(None, normalise_email(body.guest_email))
    else:
        if body.guest_email is not None:
            raise AppError(
                "VALIDATION_ERROR",
                errors=[FieldError("guest_email", "a signed-in customer orders with the account")],
            )
        buyer = Buyer(user.id)
    address = body.address
    cmd = PlaceOrderCmd(
        lines=_lines(body.lines),
        address=Address(
            address.receiver_name, address.receiver_phone, address.ward_code, address.street
        ),
        payment_method=body.payment_method,
        expected_total=body.expected_total,
        guest_email=buyer.email,
    )
    return await orders.place(cmd, buyer, str(idempotency_key))


@router.get("")
async def list_orders(
    user: Customer,
    orders: Orders,
    status: OrderStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> OrderPage:
    found = await orders.list_mine(user, status, page, page_size)
    return OrderPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.get("/{code}")
async def get_order(
    code: Code, user: OptionalUser, orders: Orders, order_token: OrderToken = None
) -> OrderDetail:
    _buyer_only(user)
    return await orders.get(code, _access(user, order_token))


@router.post("/{code}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_order(
    code: Code, body: CancelIn, user: OptionalUser, orders: Orders, order_token: OrderToken = None
) -> None:
    _buyer_only(user)
    await orders.cancel_by_buyer(code, _access(user, order_token), body.reason)


@router.post(
    "/{code}/tracking-link",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_sign_in)],
    response_class=Response,
)
async def tracking_link(code: Code, body: TrackingLinkIn, orders: Orders) -> Response:
    """202 whatever happens: the answer never says whether the order or the e-mail exist."""
    await orders.resend_tracking_link(code, body.email)
    return Response(status_code=status.HTTP_202_ACCEPTED)
