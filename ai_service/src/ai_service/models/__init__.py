"""SQLAlchemy models of schema `ai` (B4 5).

Every model is imported here, so `Base.metadata` is complete wherever `ai_service.models` is
imported (Alembic env imports `ai_service.models.base`, which runs this file first).
"""

from ai_service.models.ai_cost_record import AICostRecord
from ai_service.models.conversation import ChatMessage, Conversation, PendingAction
from ai_service.models.outfit_suggestion import OutfitSuggestion
from ai_service.models.search_document import SearchDocument
from ai_service.models.tryon import PhotoConsent, TryOnJob, TryOnJobItem, UserPhoto
from ai_service.models.webcam import WebcamSession

__all__ = [
    "AICostRecord",
    "ChatMessage",
    "Conversation",
    "OutfitSuggestion",
    "PendingAction",
    "PhotoConsent",
    "SearchDocument",
    "TryOnJob",
    "TryOnJobItem",
    "UserPhoto",
    "WebcamSession",
]
