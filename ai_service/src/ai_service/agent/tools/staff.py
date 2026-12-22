"""Staff and admin read tools: list_orders, low_stock, sales_report (B7 4-4)."""

from __future__ import annotations

from datetime import date
from typing import Any, ClassVar, Literal
from urllib.parse import quote, urlencode

from pydantic import BaseModel, Field, model_validator

from ai_service.agent.tools.base import CoreBackedTool, ToolRuntime
from ai_service.agent.tools.catalog import vnd
from ai_service.agent.tools.orders import ORDER_STATUS_VI, order_line
from ai_service.domain.cards import (
    OrderCardItem,
    OrdersCard,
    StockCard,
    StockCardItem,
    ToolResult,
)
from ai_service.domain.guardrail import free_text

MAX_REPORT_DAYS = 92
OrderStatus = Literal[
    "AWAITING_PAYMENT",
    "AWAITING_CONFIRMATION",
    "CONFIRMED",
    "SHIPPING",
    "DELIVERED",
    "CANCELLED",
    "DELIVERY_FAILED",
    "RETURNED",
]


class ListOrdersArgs(BaseModel):
    status: OrderStatus | None = Field(
        None, description='order status, e.g. "AWAITING_CONFIRMATION" for orders to confirm'
    )
    q: str | None = Field(
        None, max_length=100, description='order code, phone or email, e.g. "0900000099"'
    )
    limit: int = Field(10, ge=1, le=20, description="number of orders to return, 1-20")


class ListOrdersTool(CoreBackedTool):
    name: ClassVar[str] = "list_orders"
    label: ClassVar[str] = "Đang lọc đơn hàng"
    description: ClassVar[str] = (
        "List store orders, newest first, filtered by status or by order code, phone or email. "
        "Use it when a staff member looks for orders or needs an order's current state. Do not "
        "use it to change an order (use update_order_status) or for revenue figures."
    )
    args_schema: ClassVar[type[BaseModel]] = ListOrdersArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, ListOrdersArgs)
        filters = {"status": args.status, "q": args.q, "page_size": args.limit}
        query = urlencode({k: v for k, v in filters.items() if v}, quote_via=quote)
        page = await self._core.request(
            "GET", f"/admin/orders?{query}", runtime.context.access_token
        )
        if not page["items"]:
            return ToolResult(content="Không có đơn hàng nào khớp bộ lọc.")
        lines = [_staff_line(order) for order in page["items"]]
        lines.append(f"Tổng số đơn khớp bộ lọc: {page['total']}")
        lines.append(SHOWN_AS_TABLE)
        card = OrdersCard(
            items=[_order_item(order) for order in page["items"]],
            total=page["total"],
            status=args.status,
            q=args.q,
        )
        return ToolResult(content="\n".join(lines), card=card)


# The model reads this under the rows (ADR 0043): the user sees them as a table already.
SHOWN_AS_TABLE = (
    "(Người dùng đã thấy các dòng trên trong một bảng có link bên dưới câu trả lời: không liệt "
    "kê lại; chỉ nêu điều đáng chú ý và việc nên làm tiếp.)"
)


def _order_item(order: dict[str, Any]) -> OrderCardItem:
    payment = order["payment"]
    return OrderCardItem(
        id=order["id"],
        code=order["code"],
        status=order["status"],
        created_at=order["created_at"],
        total=order["total"],
        item_count=order["item_count"],
        receiver_name=free_text(order["receiver_name"]),
        receiver_phone=order["receiver_phone"],
        payment_method=payment["method"],
        payment_status=payment["status"],
        is_guest=order["is_guest"],
        needs_call=_needs_call(order),
    )


def _needs_call(order: dict[str, Any]) -> bool:
    return (
        order["status"] == "AWAITING_CONFIRMATION"
        and not order["phone_call_checked"]
        and order["is_guest"]
        and order["payment"]["method"] == "COD"
    )


def _staff_line(order: dict[str, Any]) -> str:
    buyer = f"{free_text(order['receiver_name'])} ({order['receiver_phone']})"
    guest = ", khách vãng lai" if order["is_guest"] else ""
    return f"{order_line(order)}; khách {buyer}{guest}; {_phone_check(order)}"


def _phone_check(order: dict[str, Any]) -> str:
    """BR13 asks for the call only before confirming a guest's COD order; say so, or the model
    refuses to confirm any order that was never phoned."""
    if order["phone_call_checked"]:
        return "đã gọi xác nhận"
    if order["is_guest"] and order["payment"]["method"] == "COD":
        return "chưa gọi xác nhận (bắt buộc gọi trước khi xác nhận đơn)"
    return "chưa gọi xác nhận (đơn này không bắt buộc gọi)"


class LowStockArgs(BaseModel):
    limit: int = Field(10, ge=1, le=20, description="number of SKUs to return, 1-20")


class LowStockTool(CoreBackedTool):
    name: ClassVar[str] = "low_stock"
    label: ClassVar[str] = "Đang xem hàng sắp hết"
    description: ClassVar[str] = (
        "List the SKUs at or below the low-stock threshold, lowest first. Use it when a staff "
        'member asks what is running out, e.g. "hàng nào sắp hết". Do not use it for one '
        "product's colors and sizes (use get_product)."
    )
    args_schema: ClassVar[type[BaseModel]] = LowStockArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, LowStockArgs)
        page = await self._core.request(
            "GET",
            f"/admin/inventory?low_stock=true&page_size={args.limit}",
            runtime.context.access_token,
        )
        if not page["items"]:
            return ToolResult(content="Không có SKU nào sắp hết hàng.")
        lines = [
            f"- {r['sku']}: {r['product_name']}, màu {r['color']}, size {r['size']}, "
            f"còn {r['stock']}"
            for r in page["items"]
        ]
        lines.append(f"Tổng số SKU sắp hết: {page['total']}")
        lines.append(SHOWN_AS_TABLE)
        card = StockCard(
            items=[
                StockCardItem(
                    variant_id=r["variant_id"],
                    product_id=r["product_id"],
                    sku=r["sku"],
                    product_name=r["product_name"],
                    color=r["color"],
                    size=r["size"],
                    stock=r["stock"],
                )
                for r in page["items"]
            ],
            total=page["total"],
        )
        return ToolResult(content="\n".join(lines), card=card)


class SalesReportArgs(BaseModel):
    from_date: date = Field(description='first day, YYYY-MM-DD, e.g. "2026-11-01"')
    to_date: date = Field(description='last day, YYYY-MM-DD, e.g. "2026-11-30"')

    @model_validator(mode="after")
    def _range(self) -> SalesReportArgs:
        days = (self.to_date - self.from_date).days + 1
        if not 1 <= days <= MAX_REPORT_DAYS:
            raise ValueError(f"from_date..to_date must cover 1 to {MAX_REPORT_DAYS} days")
        return self


class SalesReportTool(CoreBackedTool):
    name: ClassVar[str] = "sales_report"
    label: ClassVar[str] = "Đang lập báo cáo doanh thu"
    description: ClassVar[str] = (
        "Get revenue, order counts by status and the top 5 products for a date range of at most "
        '92 days. Use it when an admin asks about sales, e.g. "doanh thu tuần này". Do not use '
        "it to list individual orders (use list_orders)."
    )
    args_schema: ClassVar[type[BaseModel]] = SalesReportArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, SalesReportArgs)
        report = await self._core.request(
            "GET",
            f"/admin/reports/summary?from={args.from_date}&to={args.to_date}",
            runtime.context.access_token,
        )
        return ToolResult(content=_report_text(args, report))


TOP_PRODUCTS_SHOWN = 5  # B7 4-4: top 5; core answers 10 (plan c9 D16)


def _report_text(args: SalesReportArgs, report: dict[str, Any]) -> str:
    statuses = ", ".join(
        f"{ORDER_STATUS_VI[status]}: {count}"
        for status, count in report["orders_by_status"].items()
    )
    top = "\n".join(
        f"  {n}. {p['product_name']}: {p['quantity']} chiếc, {vnd(p['revenue'])}"
        for n, p in enumerate(report["top_products"][:TOP_PRODUCTS_SHOWN], start=1)
    )
    aov = report.get("aov")
    average = vnd(aov) if aov is not None else "chưa có (không có đơn đã giao)"
    return (
        f"Báo cáo từ {args.from_date:%d/%m/%Y} đến {args.to_date:%d/%m/%Y}\n"
        f"Doanh thu (đơn đã giao): {vnd(report['revenue'])}\n"
        f"Giá trị đơn trung bình (đơn đã giao): {average}\n"
        f"Số đơn theo trạng thái: {statuses or 'không có đơn'}\n"
        f"Sản phẩm bán chạy:\n{top or '  chưa có'}"
    )
