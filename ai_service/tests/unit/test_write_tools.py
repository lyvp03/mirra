"""CF-10: add_to_cart and update_order_status (B7 4-6) against the fake core."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from ai_service.agent.state import AgentContext
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.writes import (
    AddToCartArgs,
    AddToCartTool,
    UpdateOrderStatusArgs,
    UpdateOrderStatusTool,
)
from ai_service.core.errors import AppError
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.catalog_data import variant_id

GRACE_S = variant_id("grace-top", "Trắng", "S")


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


def runtime(core: FakeCoreApiClient, key: str, role: Role) -> ToolRuntime:
    context = AgentContext(
        conversation_id=uuid4(),
        role=role,
        user_id=uuid4(),
        guest_session_id=None,
        access_token=core.token_for(key),
        trace_id="t",
    )
    return ToolRuntime(context)


def grace(quantity: int = 1, **kwargs) -> AddToCartArgs:
    values = {"slug": "grace-top", "color": "trắng", "size": "s", "quantity": quantity}
    return AddToCartArgs(**{**values, **kwargs})


def writes(core: FakeCoreApiClient) -> list[tuple[str, str]]:
    return [(m, p) for m, p, _ in core.calls if m in ("PUT", "POST")]


# --------------------------------------------------------------------------- add_to_cart


async def test_add_to_cart_adds_to_the_quantity_already_there(core) -> None:
    lan = runtime(core, "cus_lan", Role.CUSTOMER)  # already has 1 Grace Top S
    result = await AddToCartTool(core).run(grace(2), lan)
    assert writes(core) == [("PUT", f"/cart/items/{GRACE_S}")]
    cart = await core.request("GET", "/cart", core.token_for("cus_lan"))
    assert [i["quantity"] for i in cart["items"]] == [3]
    assert "Đã thêm 2" in result.content and "3" in result.content


async def test_add_to_cart_summary_is_fixed_text_with_the_product_name(core) -> None:
    summary = await AddToCartTool(core).summary(grace(1), runtime(core, "cus_lan", Role.CUSTOMER))
    assert summary == "Thêm Grace Top, màu trắng, size s, số lượng 1 vào giỏ"
    assert writes(core) == []


async def test_add_to_cart_summary_falls_back_to_the_slug(core) -> None:
    args = grace(1, slug="khong-co")
    summary = await AddToCartTool(core).summary(args, runtime(core, "cus_lan", Role.CUSTOMER))
    assert summary.startswith("Thêm khong-co,")


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (grace(1, size="XXL"), "NOT_FOUND"),  # no such variant
        (grace(10), "VALIDATION_ERROR"),  # 1 in the cart + 10 > BR05
        (AddToCartArgs(slug="fleur-top", color="Kem", size="L", quantity=1), "OUT_OF_STOCK"),
    ],
)
async def test_add_to_cart_errors_reach_the_model(core, args, code) -> None:
    with pytest.raises(AppError) as exc:
        await AddToCartTool(core).run(args, runtime(core, "cus_lan", Role.CUSTOMER))
    assert exc.value.code == code


@pytest.mark.parametrize("quantity", [0, 11])
def test_add_to_cart_quantity_bounds(quantity: int) -> None:
    with pytest.raises(ValidationError):
        grace(quantity)


# --------------------------------------------------------------------------- update_order_status


@pytest.mark.parametrize(
    "kwargs",
    [
        {"action": "ship"},  # no tracking number
        {"action": "cancel"},  # no reason
        {"action": "delivery_failed", "reason": "  "},
        {"action": "refund"},
    ],
)
def test_status_arguments_missing_data_are_rejected_before_any_card(kwargs) -> None:
    with pytest.raises(ValidationError):
        UpdateOrderStatusArgs(order_code="2611030004", **kwargs)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"action": "confirm"}, "Chuyển đơn 2611030002 sang Đã xác nhận"),
        (
            {"action": "ship", "tracking_no": "VD9"},
            "Chuyển đơn 2611030002 sang Đang giao, mã vận đơn VD9",
        ),
        (
            {"action": "cancel", "reason": "khách đổi ý"},
            "Chuyển đơn 2611030002 sang Đã hủy, lý do: khách đổi ý",
        ),
        (
            {"action": "confirm", "phone_checked": True},
            "Chuyển đơn 2611030002 sang Đã xác nhận, đã gọi xác nhận khách",
        ),
    ],
)
async def test_status_summary(core, kwargs, expected) -> None:
    args = UpdateOrderStatusArgs(order_code="2611030002", **kwargs)
    tool = UpdateOrderStatusTool(core)
    assert await tool.summary(args, runtime(core, "staff_hoa", Role.STAFF)) == expected


async def test_status_change_calls_the_core_action_route(core) -> None:
    args = UpdateOrderStatusArgs(
        order_code="2611030004", action="delivery_failed", reason="vắng nhà"
    )
    result = await UpdateOrderStatusTool(core).run(args, runtime(core, "staff_hoa", Role.STAFF))
    [(method, path)] = writes(core)
    assert method == "POST" and path.endswith("/delivery-failed")
    assert "Giao thất bại" in result.content


async def test_status_errors_from_core_are_passed_on(core) -> None:
    staff = runtime(core, "staff_hoa", Role.STAFF)
    shipping = UpdateOrderStatusArgs(order_code="2611030004", action="cancel", reason="x")
    with pytest.raises(AppError) as exc:
        await UpdateOrderStatusTool(core).run(shipping, staff)
    assert exc.value.code == "INVALID_TRANSITION"  # only an admin cancels goods in transit
    unknown = UpdateOrderStatusArgs(order_code="9999999999", action="deliver")
    with pytest.raises(AppError) as exc:
        await UpdateOrderStatusTool(core).run(unknown, staff)
    assert exc.value.code == "NOT_FOUND"


async def test_preflight_asks_for_the_phone_check_of_a_guest_cod_order(core) -> None:
    tool, staff = UpdateOrderStatusTool(core), runtime(core, "staff_hoa", Role.STAFF)
    guest = UpdateOrderStatusArgs(order_code="2611030010", action="confirm")
    with pytest.raises(AppError) as exc:
        await tool.preflight(guest, staff)
    assert exc.value.code == "PHONE_CHECK_REQUIRED"
    await tool.preflight(guest.model_copy(update={"phone_checked": True}), staff)
    member = UpdateOrderStatusArgs(order_code="2611030002", action="confirm")
    await tool.preflight(member, staff)
    assert writes(core) == []
