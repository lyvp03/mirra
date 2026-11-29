"""OutfitSuggestionRepository (B6 4-1). It never commits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.models.outfit_suggestion import OutfitSuggestion


class OutfitSuggestionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, suggestion: OutfitSuggestion) -> OutfitSuggestion:
        self._session.add(suggestion)
        await self._session.flush()
        return suggestion

    async def get(self, id: UUID) -> OutfitSuggestion | None:
        return await self._session.get(OutfitSuggestion, id)

    async def list_for_anchor(
        self, conversation_id: UUID, anchor_variant_id: UUID
    ) -> list[OutfitSuggestion]:
        result = await self._session.scalars(
            select(OutfitSuggestion).where(
                OutfitSuggestion.conversation_id == conversation_id,
                OutfitSuggestion.anchor_variant_id == anchor_variant_id,
            )
        )
        return list(result)
