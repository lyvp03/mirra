"""suggest_outfit (B7 4-4). The work is OutfitService's, reached through a domain Protocol (D6).

Not a write tool: it only stores its own suggestion, nothing of the customer's changes (B7 4-2).
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ai_service.agent.tools.base import AgentTool, ToolRuntime
from ai_service.agent.tools.catalog import SLUG_PATTERN
from ai_service.domain.cards import ToolResult
from ai_service.domain.outfit import OutfitRequest, OutfitSuggester


class SuggestOutfitArgs(BaseModel):
    slug: str = Field(
        pattern=SLUG_PATTERN,
        max_length=200,
        description='slug of the item to build around, e.g. "aurelia-top"',
    )
    color: str = Field(min_length=1, max_length=50, description='its color, e.g. "Kem"')
    occasion: str | None = Field(
        None, max_length=100, description='where it will be worn, e.g. "đi làm"'
    )
    budget_max: int | None = Field(
        None, ge=0, description='maximum total of the set in VND, "dưới 800k" = 800000'
    )
    partner_slug: str | None = Field(
        None,
        pattern=SLUG_PATTERN,
        max_length=200,
        description="slug of the second item, only when both items of the set are already decided: "
        'the customer named them, or wants the set you just described, e.g. "sunny-shorts"',
    )
    partner_color: str | None = Field(
        None,
        min_length=1,
        max_length=50,
        description='color of the second item, with partner_slug, e.g. "Xanh nhạt"',
    )


class SuggestOutfitTool(AgentTool):
    name: ClassVar[str] = "suggest_outfit"
    label: ClassVar[str] = "Đang phối đồ"
    description: ClassVar[str] = (
        "Suggest 1 to 3 outfit sets (one top and one bottom) built around one item. Use it when "
        "the customer asks to mix and match; if they named no item, first use search_products to "
        "pick one. To swap one item of a set, call it again with the item they keep. To show one "
        "exact set, for example so the customer can try it on, give both items with their colors "
        "(partner_slug, partner_color). Do not use it for dresses, shoes or bags."
    )
    args_schema: ClassVar[type[BaseModel]] = SuggestOutfitArgs

    def __init__(self, outfits: OutfitSuggester) -> None:
        self._outfits = outfits

    async def run(self, args: BaseModel, runtime: ToolRuntime) -> ToolResult:
        assert isinstance(args, SuggestOutfitArgs)
        request = OutfitRequest(
            conversation_id=runtime.context.conversation_id,
            **args.model_dump(),
        )
        result = await self._outfits.propose(request, runtime.context.access_token)
        return ToolResult(content=result.message, card=result.card)
