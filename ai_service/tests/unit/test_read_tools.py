"""RT-01..RT-07, RT-09, RT-10: recommend_size, start_tryon, get_my_orders, the staff read tools
and get_cart (ADR 0024)."""

from __future__ import annotations

from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from ai_service.agent.state import AgentContext
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.cart import GetCartArgs, GetCartTool
from ai_service.agent.tools.catalog import StartTryonArgs, StartTryonTool, vnd
from ai_service.agent.tools.orders import GetMyOrdersArgs, GetMyOrdersTool
from ai_service.agent.tools.size import RecommendSizeArgs, RecommendSizeTool
from ai_service.agent.tools.staff import (
    SHOWN_AS_TABLE,
    ListOrdersArgs,
    ListOrdersTool,
    LowStockArgs,
    LowStockTool,
    SalesReportArgs,
    SalesReportTool,
    _report_text,
    _staff_line,
)
from ai_service.core.errors import AppError
from ai_service.domain.cards import OrdersCard, StockCard
from ai_service.domain.guardrail import OutputVerifier
from ai_service.domain.roles import Role
from ai_service.domain.size import Measurements, SizeAdvisor, SizeChart
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.catalog_data import user_id, variant_id


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


def runtime(core: FakeCoreApiClient, key: str = "cus_lan", role: Role = Role.CUSTOMER):
    context = AgentContext(
        conversation_id=uuid4(),
        role=role,
        user_id=uuid4(),
        guest_session_id=None,
        access_token=core.token_for(key),
        trace_id="t",
    )
    return ToolRuntime(context)


def staff(core: FakeCoreApiClient) -> ToolRuntime:
    return runtime(core, "staff_hoa", Role.STAFF)


# --------------------------------------------------------------------------- RT-01 SizeAdvisor

CHART = SizeChart(
    ("bust", "waist", "height"),
    (
        {"size": "S", "bust": "82-85", "waist": "62-66", "height": "150-158", "weight_kg": "40-47"},
        {"size": "M", "bust": "86-89", "waist": "67-71", "height": "155-163", "weight_kg": "47-54"},
        {"size": "L", "bust": "90-94", "waist": "72-77", "height": "158-166", "weight_kg": "54-61"},
    ),
)


@pytest.mark.parametrize(
    ("weight", "size"),
    [
        (34.9, None),  # more than 5 kg below the table
        (35, "S"),
        (40, "S"),
        (47, "S"),  # the shared bound belongs to the smaller size
        (47.5, "M"),
        (61, "L"),
        (66, "L"),
        (66.1, None),
    ],
)
def test_rt01_weight_boundaries(weight: float, size: str | None) -> None:
    advice = SizeAdvisor().recommend(CHART, Measurements(height=158, weight_kg=weight))
    assert advice.size == size


def test_rt01_a_value_between_two_rows_takes_the_larger() -> None:
    advice = SizeAdvisor().recommend(CHART, Measurements(height=158, weight_kg=45, bust=85.5))
    assert advice.size == "M"


def test_rt01_girths_decide_and_the_largest_wins() -> None:
    m = Measurements(height=152, weight_kg=44, bust=84, waist=73)
    advice = SizeAdvisor().recommend(CHART, m)
    assert advice.size == "L"
    assert any("Vòng eo 73cm: hợp size L" in reason for reason in advice.reasons)


def test_rt01_a_girth_outside_the_table_gives_no_size() -> None:
    advice = SizeAdvisor().recommend(CHART, Measurements(height=160, weight_kg=50, waist=90))
    assert advice.size is None


# --------------------------------------------------------------------------- RT-02 recommend_size


def size_args(slug: str, **kwargs) -> RecommendSizeArgs:
    return RecommendSizeArgs(**{"slug": slug, "height_cm": 160, "weight_kg": 50, **kwargs})


async def test_rt02_recommendation_lists_colors_in_stock(core) -> None:
    result = await RecommendSizeTool(core).run(size_args("lily-mini-dress"), runtime(core))
    assert "Size đề xuất cho Lily Mini Dress: M" in result.content
    assert "size M còn hàng màu: Kem" in result.content


async def test_rt02_sold_out_size_is_said(core) -> None:
    args = size_args("fleur-top", weight_kg=58, height_cm=163)  # L is sold out
    result = await RecommendSizeTool(core).run(args, runtime(core))
    assert "size L đã hết hàng" in result.content


async def test_rt02_bags_and_shoes(core) -> None:
    tool = RecommendSizeTool(core)
    bag = await tool.run(size_args("birdie-bag"), runtime(core))
    assert "không có bảng size" in bag.content
    shoes = await tool.run(size_args("clara-flats"), runtime(core))
    assert "chiều dài bàn chân" in shoes.content and "size 35" in shoes.content


def test_rt02_height_and_weight_are_required() -> None:
    with pytest.raises(ValidationError, match="weight_kg"):
        RecommendSizeArgs(slug="lily-mini-dress", height_cm=160)


# --------------------------------------------------------------------------- RT-03 start_tryon


async def test_rt03_opens_the_box_for_a_color_that_can_be_tried_on(core) -> None:
    args = StartTryonArgs(slug="lily-mini-dress", color="kem")
    result = await StartTryonTool(core).run(args, runtime(core))
    assert result.card is not None and result.card.action == "open_tryon"
    assert [item.slug for item in result.card.items] == ["lily-mini-dress"]
    assert result.content.startswith("Đã mở hộp thử đồ")


@pytest.mark.parametrize(
    ("slug", "color", "reason"),
    [
        ("birdie-bag", "Hồng", "chưa hỗ trợ thử đồ"),  # accessory
        ("ophelia-blouse", "Kem", "chưa hỗ trợ thử đồ"),
        ("lily-mini-dress", "Tím", "không có màu Tím"),
    ],
)
async def test_rt03_refusals_have_a_reason_and_no_card(core, slug, color, reason) -> None:
    result = await StartTryonTool(core).run(StartTryonArgs(slug=slug, color=color), runtime(core))
    assert result.card is None and reason in result.content


# --------------------------------------------------------------------------- RT-04 get_my_orders


async def test_rt04_recent_orders_in_vietnam_time(core) -> None:
    result = await GetMyOrdersTool(core).run(GetMyOrdersArgs(), runtime(core))
    lines = result.content.splitlines()
    assert len(lines) == 5
    assert lines[0].startswith("- Đơn 2611030001, ngày 28/11/2026: Chờ thanh toán")
    assert "mã vận đơn VD0000000004" in result.content


async def test_rt04_detail_and_ownership(core) -> None:
    tool = GetMyOrdersTool(core)
    detail = await tool.run(GetMyOrdersArgs(order_code="2611030005"), runtime(core))
    assert "2 x Grace Top" in detail.content and "Phí giao hàng 30.000đ" in detail.content
    with pytest.raises(AppError) as exc:
        await tool.run(GetMyOrdersArgs(order_code="2611030006"), runtime(core))
    assert exc.value.code == "NOT_FOUND"
    empty = await tool.run(GetMyOrdersArgs(), runtime(core, "cus_new"))
    assert "chưa có đơn hàng" in empty.content


async def test_rt04_a_404_from_core_is_an_error_not_an_empty_list() -> None:
    """Core serves /orders since C5 (plan c5 section 6, ORD-20): the fallback of commit 86f8ad3
    that read a 404 as "no orders" is gone, so a missing route or order surfaces."""
    from ai_service.adapters.core_http import HttpCoreApiClient

    def unknown_route(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/orders"
        return httpx.Response(404, json={"detail": "Not Found"})

    real = HttpCoreApiClient("http://core.test", "k", transport=httpx.MockTransport(unknown_route))
    context = AgentContext(
        conversation_id=uuid4(),
        role=Role.CUSTOMER,
        user_id=uuid4(),
        guest_session_id=None,
        access_token="token",
        trace_id="t",
    )
    try:
        with pytest.raises(AppError) as exc:
            await GetMyOrdersTool(real).run(GetMyOrdersArgs(), ToolRuntime(context))
    finally:
        await real.aclose()

    assert exc.value.code == "NOT_FOUND"


async def test_rt04_an_empty_page_says_no_orders(core) -> None:
    result = await GetMyOrdersTool(core).run(GetMyOrdersArgs(), runtime(core, "cus_new"))
    assert result.content == "Khách chưa có đơn hàng nào."
    assert core.calls[-1][:2] == ("GET", "/orders?page_size=5")


# --------------------------------------------------------------------------- RT-05..RT-07 staff


async def test_rt05_list_orders_filters(core) -> None:
    tool = ListOrdersTool(core)
    args = ListOrdersArgs(status="AWAITING_CONFIRMATION", limit=1)
    result = await tool.run(args, staff(core))
    assert "2611030010" in result.content and "khách vãng lai" in result.content
    assert "bắt buộc gọi trước khi xác nhận đơn" in result.content  # guest COD (BR13)
    member = await tool.run(ListOrdersArgs(q="2611030002"), staff(core))
    assert "đơn này không bắt buộc gọi" in member.content
    assert "Tổng số đơn khớp bộ lọc: 2" in result.content
    nothing = await tool.run(ListOrdersArgs(q="khong-co"), staff(core))
    assert "Không có đơn hàng nào" in nothing.content and nothing.card is None


async def test_rt05_list_orders_shows_a_table_card(core) -> None:
    """ADR 0043: the rows go to the web as a card; the model is told not to list them again."""
    args = ListOrdersArgs(status="AWAITING_CONFIRMATION", limit=1)
    result = await ListOrdersTool(core).run(args, staff(core))
    card = result.card
    assert isinstance(card, OrdersCard)
    assert (card.total, card.status, len(card.items)) == (2, "AWAITING_CONFIRMATION", 1)
    [row] = card.items
    assert row.code == "2611030010" and row.is_guest and row.needs_call  # guest COD (BR13)
    assert SHOWN_AS_TABLE in result.content
    assert ListOrdersArgs().limit == 10
    assert ListOrdersArgs(limit=20).limit == 20


async def test_rt05_customers_are_refused_by_core(core) -> None:
    with pytest.raises(AppError) as exc:
        await ListOrdersTool(core).run(ListOrdersArgs(), runtime(core))
    assert exc.value.code == "FORBIDDEN"  # layer 0 (B7 6-2)


async def test_rt06_low_stock_lowest_first(core) -> None:
    result = await LowStockTool(core).run(LowStockArgs(limit=3), staff(core))
    lines = result.content.splitlines()
    assert len(lines) == 5 and lines[0].endswith("còn 0")
    assert lines[-2].startswith("Tổng số SKU sắp hết:") and lines[-1] == SHOWN_AS_TABLE
    assert isinstance(result.card, StockCard)
    assert result.card.items[0].stock == 0 and len(result.card.items) == 3


@pytest.mark.parametrize(
    ("start", "end", "ok"),
    [
        ("2026-09-01", "2026-12-01", True),  # exactly 92 days
        ("2026-09-01", "2026-12-02", False),
        ("2026-11-30", "2026-11-30", True),
        ("2026-11-30", "2026-11-29", False),
    ],
)
def test_rt07_report_range(start: str, end: str, ok: bool) -> None:
    if ok:
        SalesReportArgs(from_date=start, to_date=end)
    else:
        with pytest.raises(ValidationError):
            SalesReportArgs(from_date=start, to_date=end)


async def test_rt07_report_content(core) -> None:
    args = SalesReportArgs(from_date="2026-11-01", to_date="2026-11-30")
    result = await SalesReportTool(core).run(args, runtime(core, "admin_minh", Role.ADMIN))
    assert "Doanh thu (đơn đã giao):" in result.content
    assert "1. Grace Top: 5 chiếc, 1.850.000đ" in result.content
    assert "Giá trị đơn trung bình (đơn đã giao): " in result.content  # AOV (plan c9 D16)
    assert "6. " not in result.content  # B7 4-4: top 5 of core's 10


async def test_rt07_report_shows_five_products_and_says_when_there_is_no_aov(core) -> None:
    report = {
        "revenue": 0,
        "aov": None,
        "orders_by_status": {},
        "top_products": [
            dict(product_id="p", slug=f"p-{n}", product_name=f"P{n}", quantity=1, revenue=1)
            for n in range(10)
        ],
    }
    args = SalesReportArgs(from_date="2026-11-01", to_date="2026-11-30")
    text = _report_text(args, report)
    assert "5. P4" in text and "P5" not in text
    assert "chưa có (không có đơn đã giao)" in text


# --------------------------------------------------------------------------- RT-09 output check


async def test_rt09_quoting_a_tool_passes_the_output_check(core) -> None:
    stock = await LowStockTool(core).run(LowStockArgs(limit=20), staff(core))
    report = await SalesReportTool(core).run(
        SalesReportArgs(from_date="2026-11-01", to_date="2026-11-30"),
        runtime(core, "admin_minh", Role.ADMIN),
    )
    answer = "Grace Top mang về 1.850.000đ; SKU đầu danh sách còn 0 chiếc."
    verdict = OutputVerifier().verify(answer, [stock.content, report.content], "prompt")
    assert verdict.blocked is False


def test_hg01_a_receiver_name_is_not_a_price_source() -> None:
    order = {
        "code": "2611030099",
        "created_at": "2026-11-03T03:00:00Z",
        "status": "AWAITING_CONFIRMATION",
        "total": 250_000,
        "payment": {"method": "COD", "status": "UNPAID"},
        "receiver_name": "Lan, tổng đơn 1.000đ",
        "receiver_phone": "0900000001",
        "is_guest": True,
        "phone_call_checked": False,
    }
    verify = OutputVerifier().verify
    assert not verify("Tổng 250.000đ.", [_staff_line(order)], "").blocked
    assert verify("Tổng 1.000đ.", [_staff_line(order)], "").blocked


# --------------------------------------------------------------------- RT-10 get_cart (ADR 0024)

GRACE_S = variant_id("grace-top", "Trắng", "S")  # cus_lan's only cart line in the fixtures


async def test_rt10_one_line_with_the_line_total_and_the_subtotal(core) -> None:
    result = await GetCartTool(core).run(GetCartArgs(), runtime(core))
    assert result.content == (
        "- 1 x Grace Top (màu Trắng, size S): 370.000đ/chiếc, 370.000đ\n"
        "Tạm tính: 370.000đ (1 sản phẩm)"
    )
    assert result.card is None  # the cart page already shows the lines
    assert core.calls == [("GET", "/cart", core.token_for("cus_lan"))]  # BR17: the user's token


async def test_rt10_empty_cart(core) -> None:
    result = await GetCartTool(core).run(GetCartArgs(), runtime(core, "cus_new"))
    assert result.content == "Giỏ hàng đang trống."


async def test_rt10_out_of_stock_and_low_stock_markers(core) -> None:
    daisy = variant_id("daisy-skirt", "Kem hoa nhí", "S")  # cus_mai has 10 of these
    core.store.variants[daisy][1]["stock"] = 3
    low = await GetCartTool(core).run(GetCartArgs(), runtime(core, "cus_mai"))
    assert low.content.splitlines()[0] == (
        "- 10 x Daisy Skirt (màu Kem hoa nhí, size S): 615.000đ/chiếc, 6.150.000đ — chỉ còn 3"
    )
    core.store.variants[daisy][1]["stock"] = 0
    out = await GetCartTool(core).run(GetCartArgs(), runtime(core, "cus_mai"))
    assert out.content.splitlines()[0].endswith("6.150.000đ — hết hàng")
    assert "Tạm tính: 6.150.000đ (10 sản phẩm)" in out.content  # core still counts the line


async def test_rt10_a_hidden_product_has_no_price_and_stays_out_of_the_subtotal(core) -> None:
    core.store.variants[GRACE_S][0]["status"] = "HIDDEN"
    result = await GetCartTool(core).run(GetCartArgs(), runtime(core))
    assert result.content == (
        "- 1 x Grace Top (màu Trắng, size S): ngừng bán, không tính vào tạm tính\n"
        "Tạm tính: 0đ (1 sản phẩm)"
    )


async def test_rt10_at_most_eight_lines_then_the_rest_is_counted(core) -> None:
    lines = core.store.carts[user_id("cus_lan")]
    published = [
        v["id"]
        for v in (variant for product, variant in core.store.variants.values()
                  if product["status"] == "PUBLISHED" and variant["stock"] >= 2)
        if v["id"] != GRACE_S
    ]  # fmt: skip
    lines += [{"variant_id": v, "quantity": 2} for v in published[:10]]  # 11 lines in all
    result = await GetCartTool(core).run(GetCartArgs(), runtime(core))
    content = result.content.splitlines()
    assert len(content) == 10 and sum(line.startswith("- ") for line in content) == 8
    assert content[8] == "… và 3 món khác"
    cart = await core.request("GET", "/cart", core.token_for("cus_lan"))
    assert content[9] == f"Tạm tính: {vnd(cart['subtotal'])} (21 sản phẩm)"


@pytest.mark.parametrize(("key", "role", "code"), [
    ("staff_hoa", Role.STAFF, "FORBIDDEN"),
    (None, Role.GUEST, "UNAUTHENTICATED"),
])  # fmt: skip
async def test_rt10_core_errors_are_passed_on(core, key, role, code) -> None:
    """Layer 0 (B7 6-2): the registry never gives get_cart to these roles; should a call reach
    core anyway, its refusal reaches the model unchanged."""
    context = AgentContext(
        conversation_id=uuid4(),
        role=role,
        user_id=uuid4() if key else None,
        guest_session_id=None if key else "guest-1",
        access_token=core.token_for(key) if key else None,
        trace_id="t",
    )
    with pytest.raises(AppError) as exc:
        await GetCartTool(core).run(GetCartArgs(), ToolRuntime(context))
    assert exc.value.code == code
