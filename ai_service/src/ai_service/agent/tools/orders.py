"""get_my_orders (B7 4-4) and the wording of orders shared with the staff tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from ai_service.agent.tools.base import CoreBackedTool, ToolRuntime
from ai_service.agent.tools.catalog import vnd
from ai_service.agent.tools.writes import ORDER_CODE_PATTERN
from ai_service.core.errors import AppError
from ai_service.domain.cards import ToolResult
from ai_service.domain.chat import VN_TZ

RECENT_ORDERS = 5
NO_ORDERS = "Khách chưa có đơn hàng nào."
ORDER_STATUS_VI: dict[str, str] = {
    "AWAITING_PAYMENT": "Chờ thanh toán",
    "AWAITING_CONFIRMATION": "Chờ xác nhận",
    "CONFIRMED": "Đã xác nhận",
    "SHIPPING": "Đang giao",
    "DELIVERED": "Đã giao",
    "CANCELLED": "Đã hủy",
    "DELIVERY_FAILED": "Giao thất bại",
    "RETURNED": "Đã hoàn hàng",
}
PAYMENT_STATUS_VI: dict[str, str] = {
    "UNPAID": "chưa thanh toán",
    "PAID": "đã thanh toán",
    "REFUND_REQUIRED": "chờ hoàn tiền",
    "REFUNDED": "đã hoàn tiền",
}


def local_date(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(VN_TZ).strftime("%d/%m/%Y")


def order_line(order: dict[str, Any]) -> str:
    payment = order["payment"]
    line = (
        f"- Đơn {order['code']}, ngày {local_date(order['created_at'])}: "
        f"{ORDER_STATUS_VI[order['status']]}; tổng {vnd(order['total'])}; "
        f"{payment['method']}, {PAYMENT_STATUS_VI[payment['status']]}"
    )
    if order.get("tracking_no"):
        line += f"; mã vận đơn {order['tracking_no']}"
    return line


class GetMyOrdersArgs(BaseModel):
    order_code: str | None = Field(
        None,
        pattern=ORDER_CODE_PATTERN,
        description='10-digit order code for one order\'s details, e.g. "2611030001"',
    )


class GetMyOrdersTool(CoreBackedTool):
    name: ClassVar[str] = "get_my_orders"
    label: ClassVar[str] = "Đang tra đơn hàng"
    description: ClassVar[str] = (
        "Get the signed-in customer's own orders: the 5 newest, or one order's details by its "
        "code. Use it when the customer asks where an order is or what they bought. Do not use "
        "it for store policies (use faq_policy) or to change an order."
    )
    args_schema: ClassVar[type[BaseModel]] = GetMyOrdersArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, GetMyOrdersArgs)
        token = runtime.context.access_token
        if args.order_code:
            order = await self._core.request("GET", f"/orders/{args.order_code}", token)
            return ToolResult(content=_detail(order))
        try:
            page = await self._core.request("GET", f"/orders?page_size={RECENT_ORDERS}", token)
        except AppError as exc:
            # Core serves /orders from roadmap C5 and answers 404 to the route before; no order
            # can exist then either (plan c4 section 6). A list never answers 404 otherwise.
            if exc.code != "NOT_FOUND":
                raise
            page = {"items": []}
        if not page["items"]:
            return ToolResult(content=NO_ORDERS)
        return ToolResult(content="\n".join(order_line(o) for o in page["items"]))


def _detail(order: dict[str, Any]) -> str:
    items = "\n".join(
        f"  + {i['quantity']} x {i['product_name']} (màu {i['color']}, size {i['size']}), "
        f"đơn giá {vnd(i['unit_price'])}"
        for i in order["items"]
    )
    return f"{order_line(order)}\n  Phí giao hàng {vnd(order['shipping_fee'])}\n{items}"
