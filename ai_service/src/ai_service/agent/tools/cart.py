"""get_cart (ADR 0024): the signed-in customer's cart, read only.

`GET /cart` answers the cart of the access token's owner (B7 4-3), so the tool takes no
arguments. The shape is core's `CartOut` (plan c4 section 2), the one `add_to_cart` reads too.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel

from ai_service.agent.tools.base import CoreBackedTool, ToolRuntime
from ai_service.agent.tools.catalog import vnd
from ai_service.domain.cards import ToolResult

MAX_LINES = 8  # B7 4-3: at most 8 items per result
EMPTY_CART = "Giỏ hàng đang trống."


def cart_line(item: dict[str, Any]) -> str:
    """One cart line for the model. The line total is the tool's arithmetic, not the model's
    (base prompt: it must never compute an amount). A hidden product stays in the cart without a
    price and outside the subtotal (ADR 0021)."""
    line = (
        f"- {item['quantity']} x {item['product_name']} (màu {item['color']}, size {item['size']})"
    )
    if not item["purchasable"]:
        return line + ": ngừng bán, không tính vào tạm tính"
    unit_price = item["unit_price"]
    line += f": {vnd(unit_price)}/chiếc, {vnd(unit_price * item['quantity'])}"
    if not item["in_stock"]:
        available = item["available"] or 0  # the stock when it is below the quantity (S06)
        line += " — hết hàng" if available == 0 else f" — chỉ còn {available}"
    return line


class GetCartArgs(BaseModel):
    """No arguments: the cart is the one of the signed-in customer."""


class GetCartTool(CoreBackedTool):
    name: ClassVar[str] = "get_cart"
    label: ClassVar[str] = "Đang xem giỏ hàng"
    description: ClassVar[str] = (
        "Read the customer's current cart: every line with product, colour, size, quantity, unit "
        "price and line total, and the subtotal. Use it whenever the customer asks what is in "
        "the cart, how much it costs, or wants advice about items in it. It changes nothing."
    )
    args_schema: ClassVar[type[BaseModel]] = GetCartArgs

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, GetCartArgs)
        cart = await self._core.request("GET", "/cart", runtime.context.access_token)
        items = cart["items"]
        if not items:
            return ToolResult(content=EMPTY_CART)
        lines = [cart_line(item) for item in items[:MAX_LINES]]
        if len(items) > MAX_LINES:
            lines.append(f"… và {len(items) - MAX_LINES} món khác")
        pieces = sum(item["quantity"] for item in items)  # as the cart page counts (S06)
        lines.append(f"Tạm tính: {vnd(cart['subtotal'])} ({pieces} sản phẩm)")
        return ToolResult(content="\n".join(lines))
