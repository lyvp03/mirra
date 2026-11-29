"""AgentTool and CoreBackedTool (B6 4-1, B7 4-3).

Tools run inside the custom `tools` node, not as LangChain tools, so `ToolRuntime` here is a small
holder for the run context (the access token of the current request, BR17). A tool raises
AppError for core errors; the node turns them into ToolMessages (B7 3-5).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.state import AgentContext
from ai_service.domain.cards import ToolResult


@dataclass(frozen=True)
class ToolRuntime:
    context: AgentContext


class AgentTool(ABC):
    name: ClassVar[str]
    label: ClassVar[str]  # Vietnamese, shown in the UI by tool.start / tool.end
    description: ClassVar[str]  # English, read by the model
    args_schema: ClassVar[type[BaseModel]]
    requires_confirmation: ClassVar[bool] = False  # write tools go through `confirm`

    @abstractmethod
    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult: ...

    async def preflight(self, args: BaseModel, runtime: ToolRuntime) -> None:
        """Write tools: raise AppError when no confirmation card should be shown. Read only."""
        return

    async def summary(self, args: BaseModel, runtime: ToolRuntime) -> str:
        """Write tools: the confirmation card text, a fixed template (B7 3-3). Read only."""
        raise NotImplementedError(f"{self.name} is a write tool without a summary")

    def llm_schema(self) -> dict[str, Any]:
        """OpenAI-style function schema, accepted by LangChain's bind_tools for every provider."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_schema.model_json_schema(),
            },
        }


class CoreBackedTool(AgentTool):
    def __init__(self, core: CoreApiClient) -> None:
        self._core = core
