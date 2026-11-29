"""AS-03: tool access by role (B7 4-2) and the P1 tool registry."""

from __future__ import annotations

from typing import Any, cast

import pytest

from ai_service.agent.tools.registry import ToolRegistry
from ai_service.domain.access import AccessPolicy
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient

ALL_ROLES = ["search_products", "get_product", "faq_policy"]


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
def test_as03_p1_registry_gives_the_read_tools_to_every_role(role: Role) -> None:
    registry = ToolRegistry(FakeCoreApiClient(), cast(Any, object()), AccessPolicy())
    assert [tool.name for tool in registry.tools_for(role)] == ALL_ROLES
