"""recommend_size (B7 4-4): SizeAdvisor on the product's chart, with the stock of that size."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field

from ai_service.agent.tools.base import CoreBackedTool, ToolRuntime
from ai_service.agent.tools.catalog import SLUG_PATTERN
from ai_service.domain.cards import ToolResult
from ai_service.domain.size import Measurements, SizeAdvice, SizeAdvisor, SizeChart


class RecommendSizeArgs(BaseModel):
    slug: str = Field(
        pattern=SLUG_PATTERN, max_length=200, description='product slug, e.g. "lily-mini-dress"'
    )
    height_cm: float = Field(ge=100, le=220, description="height in cm, e.g. 160")
    weight_kg: float = Field(ge=30, le=150, description="weight in kg, e.g. 50")
    bust_cm: float | None = Field(None, ge=50, le=160, description="bust in cm, e.g. 86")
    waist_cm: float | None = Field(None, ge=40, le=150, description="waist in cm, e.g. 66")
    hip_cm: float | None = Field(None, ge=50, le=170, description="hips in cm, e.g. 92")


class RecommendSizeTool(CoreBackedTool):
    name: ClassVar[str] = "recommend_size"
    label: ClassVar[str] = "Đang tư vấn size"
    description: ClassVar[str] = (
        "Recommend a size of one product from the customer's measurements, and say which colors "
        "have that size in stock. Use it when the user asks which size fits them and has given "
        "height and weight; ask for these first if missing. Do not use it to browse products "
        "(use search_products) or for general size questions (use faq_policy)."
    )
    args_schema: ClassVar[type[BaseModel]] = RecommendSizeArgs

    def __init__(self, core: Any, advisor: SizeAdvisor | None = None) -> None:
        super().__init__(core)
        self._advisor = advisor or SizeAdvisor()

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, RecommendSizeArgs)
        product = await self._core.request(
            "GET", f"/products/{args.slug}", runtime.context.access_token
        )
        chart = product.get("size_chart")
        if not chart:
            return ToolResult(content=f"{product['name']} chỉ có một size, không có bảng size.")
        measurements = chart["measurements"]
        if "foot_length" in measurements["measures"]:
            return ToolResult(content=_foot_table(product, measurements["rows"]))
        advice = self._advisor.recommend(
            SizeChart(tuple(measurements["measures"]), tuple(measurements["rows"])),
            Measurements(
                height=args.height_cm,
                weight_kg=args.weight_kg,
                bust=args.bust_cm,
                waist=args.waist_cm,
                hip=args.hip_cm,
            ),
        )
        return ToolResult(content=_answer(product, advice))


def _foot_table(product: dict[str, Any], rows: list[dict[str, str]]) -> str:
    table = "; ".join(f"size {r['size']}: {r['foot_length']}cm" for r in rows)
    return (
        f"{product['name']} chọn size theo chiều dài bàn chân. Hỏi khách chiều dài bàn chân rồi "
        f"so với bảng: {table}."
    )


def _answer(product: dict[str, Any], advice: SizeAdvice) -> str:
    reasons = "; ".join(advice.reasons)
    if advice.size is None:
        return f"Số đo nằm ngoài bảng size của {product['name']}. {reasons}."
    in_size = [v for v in product["variants"] if v["size"] == advice.size]
    colors = [v["color"] for v in in_size if v["in_stock"]]
    if not in_size:
        stock = f"{product['name']} không có size {advice.size}"
    elif colors:
        stock = f"size {advice.size} còn hàng màu: {', '.join(colors)}"
    else:
        stock = f"size {advice.size} đã hết hàng"
    return f"Size đề xuất cho {product['name']}: {advice.size}. {reasons}. Hiện {stock}."
