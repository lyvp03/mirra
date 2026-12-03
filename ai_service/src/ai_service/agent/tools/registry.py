"""ToolRegistry (B6 4-1): the implemented tools a role may use, filtered by AccessPolicy."""

from __future__ import annotations

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.tools.base import AgentTool
from ai_service.agent.tools.cart import GetCartTool
from ai_service.agent.tools.catalog import (
    FaqPolicyTool,
    GetProductTool,
    SearchProductsTool,
    StartTryonTool,
)
from ai_service.agent.tools.orders import GetMyOrdersTool
from ai_service.agent.tools.outfit import SuggestOutfitTool
from ai_service.agent.tools.size import RecommendSizeTool
from ai_service.agent.tools.staff import ListOrdersTool, LowStockTool, SalesReportTool
from ai_service.agent.tools.writes import AddToCartTool, UpdateOrderStatusTool
from ai_service.domain.access import AccessPolicy
from ai_service.domain.outfit import OutfitSuggester
from ai_service.domain.roles import Role
from ai_service.domain.search import ProductSearch


class ToolRegistry:
    def __init__(
        self,
        core: CoreApiClient,
        search: ProductSearch,
        policy: AccessPolicy,
        outfits: OutfitSuggester,
    ) -> None:
        self._policy = policy
        self._tools: list[AgentTool] = [  # the order of B7 4-2
            SearchProductsTool(core, search),
            GetProductTool(core),
            FaqPolicyTool(search),
            RecommendSizeTool(core),
            SuggestOutfitTool(outfits),
            StartTryonTool(core),
            GetMyOrdersTool(core),
            GetCartTool(core),  # ADR 0024
            AddToCartTool(core),
            ListOrdersTool(core),
            UpdateOrderStatusTool(core),
            LowStockTool(core),
            SalesReportTool(core),
        ]

    def tools_for(self, role: Role) -> list[AgentTool]:
        return [tool for tool in self._tools if self._policy.allowed(role, tool.name)]
