"""AS-03: tool access by role (B7 4-2) and the tool registry."""

from __future__ import annotations

from typing import Any, cast

import pytest

from ai_service.agent.tools.registry import ToolRegistry
from ai_service.domain.access import AccessPolicy
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient

READ_TOOLS = ["search_products", "get_product", "faq_policy"]
REGISTERED = {
    Role.GUEST: READ_TOOLS,
    Role.CUSTOMER: [*READ_TOOLS, "add_to_cart"],
    Role.STAFF: [*READ_TOOLS, "update_order_status"],
    Role.ADMIN: [*READ_TOOLS, "update_order_status"],
}


@pytest.mark.parametrize(
    ("role", "count"),
    [(Role.GUEST, 4), (Role.CUSTOMER, 8), (Role.STAFF, 6), (Role.ADMIN, 7)],
)
def test_as03_tool_count_per_role_matches_b7(role: Role, count: int) -> None:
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
    ],
)
def test_as03_allowed(role: Role, tool: str, allowed: bool) -> None:
    assert AccessPolicy().allowed(role, tool) is allowed


@pytest.mark.parametrize("role", list(Role))
def test_as03_registry_gives_each_role_its_implemented_tools(role: Role) -> None:
    registry = ToolRegistry(FakeCoreApiClient(), cast(Any, object()), AccessPolicy())
    tools = registry.tools_for(role)
    assert [tool.name for tool in tools] == REGISTERED[role]
    writes = [tool.name for tool in tools if tool.requires_confirmation]
    assert writes == [t for t in REGISTERED[role] if t not in READ_TOOLS]
