"""/admin/orders, the staff transitions and the refunds (B5 3-3, 3-4; UC20, UC23).

Staff and Admin read and move orders; refunds are the Admin's (B5 3-4). Customers and guests get
FORBIDDEN / UNAUTHENTICATED from `require_role`; the general per-IP limiter applies.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from core_api.api.deps import get_order_service, get_payment_service, require_role
from core_api.core.errors import AppError, FieldError
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.orders import (
    OrderFilter,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    StaffAction,
)
from core_api.domain.roles import Role
from core_api.schemas.admin import (
    AdminOrderDetail,
    AdminOrderPage,
    RefundCmd,
    RefundPage,
    RefundRow,
    TransitionCmd,
)
from core_api.services.orders import OrderService
from core_api.services.payments import PaymentService

staff = APIRouter(prefix="/admin", tags=["staff"])
admin = APIRouter(prefix="/admin", tags=["staff"])
Orders = Annotated[OrderService, Depends(get_order_service)]
Payments = Annotated[PaymentService, Depends(get_payment_service)]
StaffUser = Annotated[CurrentUser, Depends(require_role(Role.STAFF, Role.ADMIN))]
AdminUser = Annotated[CurrentUser, Depends(require_role(Role.ADMIN))]
Page_ = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]


@staff.get("/orders")
async def search_orders(
    user: StaffUser,
    orders: Orders,
    status: OrderStatus | None = None,
    payment_status: PaymentStatus | None = None,
    payment_method: PaymentMethod | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Page_ = 1,
    page_size: PageSize = 20,
) -> AdminOrderPage:
    f = OrderFilter(status, payment_status, payment_method, date_from, date_to, q)
    found = await orders.search(f, page, page_size)
    return AdminOrderPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@staff.get("/orders/{id}")
async def get_order(id: UUID, user: StaffUser, orders: Orders) -> AdminOrderDetail:
    return await orders.admin_detail(id, user)


@staff.post("/orders/{id}/{action}")
async def transition(
    id: UUID,
    action: StaffAction,
    user: StaffUser,
    orders: Orders,
    body: TransitionCmd | None = None,
) -> AdminOrderDetail:
    """confirm, ship, deliver, cancel, delivery-failed, return (B5 3-3); who may do which from
    which status is the table of B6 3-3-1."""
    return await orders.staff_transition(id, action, user, body or TransitionCmd())


@admin.get("/refunds")
async def list_refunds(
    user: AdminUser,
    payments: Payments,
    status: PaymentStatus = PaymentStatus.REFUND_REQUIRED,
    page: Page_ = 1,
    page_size: PageSize = 20,
) -> RefundPage:
    """REFUND_REQUIRED by default; `?status=REFUNDED` lists the done ones."""
    if status not in (PaymentStatus.REFUND_REQUIRED, PaymentStatus.REFUNDED):
        raise AppError(
            "VALIDATION_ERROR",
            errors=[FieldError("status", "REFUND_REQUIRED or REFUNDED")],
        )
    found = await payments.list_refunds(status, page, page_size)
    return RefundPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@admin.post("/payments/{id}/refund")
async def record_refund(
    id: UUID, body: RefundCmd, user: AdminUser, payments: Payments
) -> RefundRow:
    return await payments.record_refund(id, body, user)
