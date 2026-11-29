"""ToolRegistry (B6 4-1): the implemented tools a role may use, filtered by AccessPolicy.

P1 implements the three read tools every role has; later phases register more here.
"""

from __future__ import annotations

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.tools.base import AgentTool
from ai_service.agent.tools.catalog import FaqPolicyTool, GetProductTool, SearchProductsTool
from ai_service.domain.access import AccessPolicy
from ai_service.domain.roles import Role
from ai_service.domain.search import ProductSearch


class ToolRegistry:
    def __init__(self, core: CoreApiClient, search: ProductSearch, policy: AccessPolicy) -> None:
        self._policy = policy
        self._tools: list[AgentTool] = [
            SearchProductsTool(core, search),
            GetProductTool(core),
            FaqPolicyTool(search),
        ]

    def tools_for(self, role: Role) -> list[AgentTool]:
        return [tool for tool in self._tools if self._policy.allowed(role, tool.name)]
