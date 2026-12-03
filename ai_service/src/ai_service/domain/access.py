"""AccessPolicy (B6 4-1 <<domain>>): which tools each role may use (B7 4-2, BR on roles)."""

from __future__ import annotations

from ai_service.domain.roles import Role

_EVERYONE = frozenset({"search_products", "get_product", "faq_policy"})

# B7 4-2. Counts: Guest 4, Customer 9 (8 plus `get_cart`, ADR 0024), Staff 6, Admin 7.
TOOLS_BY_ROLE: dict[Role, frozenset[str]] = {
    Role.GUEST: _EVERYONE | {"recommend_size"},
    Role.CUSTOMER: _EVERYONE
    | {"recommend_size", "suggest_outfit", "start_tryon", "get_my_orders", "get_cart"}
    | {"add_to_cart"},
    Role.STAFF: _EVERYONE | {"list_orders", "update_order_status", "low_stock"},
    Role.ADMIN: _EVERYONE | {"list_orders", "update_order_status", "low_stock", "sales_report"},
}


class AccessPolicy:
    def allowed(self, role: Role, tool: str) -> bool:
        return tool in TOOLS_BY_ROLE[role]

    def tools(self, role: Role) -> frozenset[str]:
        return TOOLS_BY_ROLE[role]
