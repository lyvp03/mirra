"""AS-03: tool access by role (B7 4-2) and the tool registry."""

from __future__ import annotations

from typing import Any, cast

import pytest

from ai_service.agent.tools.registry import ToolRegistry
from ai_service.domain.access import AccessPolicy
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient

READ_TOOLS = ["search_products", "get_product", "faq_policy"]
STAFF_TOOLS = [*READ_TOOLS, "list_orders", "update_order_status", "low_stock"]
REGISTERED = {  # B7 4-2, plus get_cart for Customers (ADR 0024)
    Role.GUEST: [*READ_TOOLS, "recommend_size"],
    Role.CUSTOMER: [
        *READ_TOOLS,
        "recommend_size",
        "suggest_outfit",
        "start_tryon",
        "get_my_orders",
        "get_cart",
        "add_to_cart",
    ],
    Role.STAFF: STAFF_TOOLS,
    Role.ADMIN: [*STAFF_TOOLS, "sales_report"],
}
WRITE_TOOLS = {"add_to_cart", "update_order_status"}


@pytest.mark.parametrize(
    ("role", "count"),
    [(Role.GUEST, 4), (Role.CUSTOMER, 9), (Role.STAFF, 6), (Role.ADMIN, 7)],
)
def test_as03_tool_count_per_role_matches_b7_and_adr_0024(role: Role, count: int) -> None:
    assert len(AccessPolicy().tools(role)) == count


@pytest.mark.parametrize(
    ("role", "tool", "allowed"),
    [
        (Role.GUEST, "add_to_cart", False),  # H1
        (Role.CUSTOMER, "update_order_status", False),  # H2
        (Role.STAFF, "update_order_status", True),  # H3
        (Role.CUSTOMER, "add_to_cart", True),  # H4
        (Role.GUEST, "recommend_size", True),
        (Role.STAFF, "recommend_size", False),
        (Role.ADMIN, "sales_report", True),
        (Role.STAFF, "sales_report", False),
        (Role.CUSTOMER, "unknown_tool", False),
        (Role.CUSTOMER, "get_cart", True),  # ADR 0024: Customers only
        (Role.GUEST, "get_cart", False),
        (Role.STAFF, "get_cart", False),
        (Role.ADMIN, "get_cart", False),
    ],
)
def test_as03_allowed(role: Role, tool: str, allowed: bool) -> None:
    assert AccessPolicy().allowed(role, tool) is allowed


@pytest.mark.parametrize("role", list(Role))
def test_as03_registry_gives_each_role_its_implemented_tools(role: Role) -> None:
    registry = ToolRegistry(
        FakeCoreApiClient(), cast(Any, object()), AccessPolicy(), cast(Any, object())
    )
    tools = registry.tools_for(role)
    assert [tool.name for tool in tools] == REGISTERED[role]
    writes = [tool.name for tool in tools if tool.requires_confirmation]
    assert writes == [t for t in REGISTERED[role] if t in WRITE_TOOLS]
