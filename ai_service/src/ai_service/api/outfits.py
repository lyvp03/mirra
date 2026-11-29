"""/ai/v1/outfits (B5 4-1, UC31, UC32): redraw a suggested set card."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ai_service.api.chat import ActorDep, get_chat_stack
from ai_service.services.outfit import OutfitService, OutfitSuggestionOut

router = APIRouter(prefix="/outfits", tags=["outfits"])


async def get_outfit_service(request: Request) -> OutfitService:
    return await get_chat_stack(request).outfits()


@router.get("/{outfit_id}")
async def get_outfit(
    outfit_id: UUID,
    actor: ActorDep,
    service: Annotated[OutfitService, Depends(get_outfit_service)],
) -> OutfitSuggestionOut:
    return await service.get(outfit_id, actor)
