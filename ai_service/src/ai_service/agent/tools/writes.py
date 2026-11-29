"""The two write tools (B7 4-6): add_to_cart (BR05, BR17) and update_order_status (BR08, BR13).

Both run only after the user confirmed (graph node `run_write`). Who may change which status stays
core's rule: the tool passes its errors on, it does not check them again.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, model_validator

from ai_service.agent.tools.base import CoreBackedTool, ToolRuntime
from ai_service.agent.tools.catalog import SLUG_PATTERN
from ai_service.core.errors import AppError
from ai_service.domain.cards import ToolResult

ORDER_CODE_PATTERN = r"^\d{10}$"
Action = Literal["confirm", "ship", "deliver", "delivery_failed", "return", "cancel"]
TARGET_STATUS: dict[str, str] = {  # user-facing names of the status each action leads to
    "confirm": "Đã xác nhận",
    "ship": "Đang giao",
    "deliver": "Đã giao",
    "delivery_failed": "Giao thất bại",
    "return": "Đã hoàn hàng",
    "cancel": "Đã hủy",
}


class AddToCartArgs(BaseModel):
    slug: str = Field(
        pattern=SLUG_PATTERN, max_length=200, description='product slug, e.g. "lily-mini-dress"'
    )
    color: str = Field(min_length=1, max_length=50, description='color, e.g. "Kem"')
    size: str = Field(min_length=1, max_length=10, description='size, e.g. "M"')
    quantity: int = Field(1, ge=1, le=10, description="how many to add, e.g. 1")


class AddToCartTool(CoreBackedTool):
    name: ClassVar[str] = "add_to_cart"
    label: ClassVar[str] = "Đang thêm vào giỏ"
    description: ClassVar[str] = (
        "Add one product, in a chosen color and size, to the customer's cart. Use it when the "
        "customer asks to add or buy a specific item and you know its color and size; check them "
        "with get_product first. Do not use it to place an order or to change quantities of other "
        "items. The customer confirms before it runs."
    )
    args_schema: ClassVar[type[BaseModel]] = AddToCartArgs
    requires_confirmation: ClassVar[bool] = True

    async def summary(self, args: BaseModel, runtime: ToolRuntime) -> str:
        assert isinstance(args, AddToCartArgs)
        try:
            name = (await self._product(args.slug, runtime))["name"]
        except AppError:
            name = args.slug  # the card still has to be shown; running the tool reports the error
        return f"Thêm {name}, màu {args.color}, size {args.size}, số lượng {args.quantity} vào giỏ"

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, AddToCartArgs)
        product = await self._product(args.slug, runtime)
        variant = _variant(product, args.color, args.size)
        token = runtime.context.access_token
        cart = await self._core.request("GET", "/cart", token)
        current = sum(
            line["quantity"] for line in cart["items"] if line["variant_id"] == variant["id"]
        )
        total = current + args.quantity  # PUT sets the quantity, it does not add (B7 4-6)
        await self._core.request("PUT", f"/cart/items/{variant['id']}", token, {"quantity": total})
        return ToolResult(
            content=(
                f"Đã thêm {args.quantity} {product['name']} (màu {variant['color']}, size "
                f"{variant['size']}) vào giỏ. Trong giỏ hiện có {total} chiếc món này."
            )
        )

    async def _product(self, slug: str, runtime: ToolRuntime) -> dict[str, Any]:
        return await self._core.request("GET", f"/products/{slug}", runtime.context.access_token)


def _variant(product: dict[str, Any], color: str, size: str) -> dict[str, Any]:
    for variant in product["variants"]:
        same_color = variant["color"].casefold() == color.casefold()
        if same_color and variant["size"].casefold() == size.casefold():
            return variant
    raise AppError("NOT_FOUND", f"{product['name']} không có màu {color} size {size}")


class UpdateOrderStatusArgs(BaseModel):
    order_code: str = Field(
        pattern=ORDER_CODE_PATTERN, description='10-digit order code, e.g. "2611030001"'
    )
    action: Action = Field(description='the change to make, e.g. "confirm" or "ship"')
    tracking_no: str | None = Field(
        None, max_length=50, description='carrier tracking number, needed for ship, e.g. "VD123"'
    )
    reason: str | None = Field(
        None,
        max_length=255,
        description='needed for cancel and delivery_failed, e.g. "khách đổi ý"',
    )
    phone_checked: bool | None = Field(
        None,
        description="true only when the staff member said they phoned the customer to confirm",
    )

    @model_validator(mode="after")
    def _required_per_action(self) -> UpdateOrderStatusArgs:
        if self.action == "ship" and not (self.tracking_no or "").strip():
            raise ValueError("ship needs tracking_no: ask for the tracking number")
        if self.action in ("cancel", "delivery_failed") and not (self.reason or "").strip():
            raise ValueError(f"{self.action} needs a reason: ask for it")
        return self


class UpdateOrderStatusTool(CoreBackedTool):
    name: ClassVar[str] = "update_order_status"
    label: ClassVar[str] = "Đang cập nhật đơn hàng"
    description: ClassVar[str] = (
        "Move one order to its next status: confirm, ship, deliver, delivery_failed, return or "
        "cancel. Use it when a staff member asks to change the status of an order you know the "
        "code of. Do not use it to look orders up (use list_orders). One order per call; the "
        "staff member confirms before it runs."
    )
    args_schema: ClassVar[type[BaseModel]] = UpdateOrderStatusArgs
    requires_confirmation: ClassVar[bool] = True

    async def preflight(self, args: BaseModel, runtime: ToolRuntime) -> None:
        """BR13: a guest's COD order needs a phone call first. Only core knows the order."""
        assert isinstance(args, UpdateOrderStatusArgs)
        if args.action != "confirm" or args.phone_checked:
            return
        order = await self._order(args.order_code, runtime)
        if order["is_guest"] and order["payment"]["method"] == "COD":
            raise AppError(
                "PHONE_CHECK_REQUIRED",
                "Đơn COD của khách vãng lai: hỏi nhân viên đã gọi xác nhận khách chưa, rồi gọi "
                "lại với phone_checked = true.",
            )

    async def summary(self, args: BaseModel, runtime: ToolRuntime) -> str:
        assert isinstance(args, UpdateOrderStatusArgs)
        text = f"Chuyển đơn {args.order_code} sang {TARGET_STATUS[args.action]}"
        if args.action == "ship":
            text += f", mã vận đơn {args.tracking_no}"
        if args.action in ("cancel", "delivery_failed"):
            text += f", lý do: {args.reason}"
        if args.action == "confirm" and args.phone_checked:
            text += ", đã gọi xác nhận khách"
        return text

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, UpdateOrderStatusArgs)
        order = await self._order(args.order_code, runtime)
        route = args.action.replace("_", "-")
        await self._core.request(
            "POST",
            f"/admin/orders/{order['id']}/{route}",
            runtime.context.access_token,
            _body(args),
        )
        return ToolResult(
            content=f"Đơn {args.order_code} đã chuyển sang {TARGET_STATUS[args.action]}."
        )

    async def _order(self, code: str, runtime: ToolRuntime) -> dict[str, Any]:
        page = await self._core.request(
            "GET", f"/admin/orders?q={code}", runtime.context.access_token
        )
        for order in page["items"]:
            if order["code"] == code:
                return order
        raise AppError("NOT_FOUND", f"Không tìm thấy đơn {code}")


def _body(args: UpdateOrderStatusArgs) -> dict[str, Any]:
    if args.action == "confirm":
        return {"phone_call_checked": bool(args.phone_checked)}
    if args.action == "ship":
        return {"tracking_no": args.tracking_no}
    if args.action in ("cancel", "delivery_failed"):
        return {"reason": args.reason}
    return {}
