"""Builders shared by the API (`main`) and the worker (`workers.app`): the adapters and cross-
cutting services that depend only on settings. It imports neither `api` nor `workers`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.gemini_embedding import GeminiEmbeddingProvider
from ai_service.adapters.image_moderation import (
    ImageModerator,
    NoImageModerator,
    OpenAIImageModerator,
    UnconfiguredImageModerator,
)
from ai_service.adapters.llm import GeminiLLMProvider, LLMProvider, OpenAILLMProvider
from ai_service.adapters.object_storage import MinioStorage
from ai_service.adapters.person_detector import MediaPipePersonDetector
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.trace_store import LangfuseTraceStore, NullTraceStore, TraceStore
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.config import Settings
from ai_service.core.cost import CostRecorder, PriceTable, TokenPrice
from ai_service.core.uow import UnitOfWork
from ai_service.repositories.ai_cost_record import SqlCostStore

SERVICE_DIR = Path(__file__).resolve().parents[2]  # ai_service/
LANGFUSE_ENVIRONMENTS = {"dev": "development", "test": "test", "prod": "production"}


logger = logging.getLogger(__name__)


def create_core(settings: Settings) -> HttpCoreApiClient | None:
    """None until CORE_API_BASE_URL is set (core-api does not exist yet)."""
    if not settings.core_api_base_url:
        return None
    return HttpCoreApiClient(
        settings.core_api_base_url,
        settings.core_service_key.get_secret_value(),
        timeout=settings.core_api_timeout_seconds,
    )


def create_embedder(settings: Settings) -> GeminiEmbeddingProvider | None:
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        return None
    return GeminiEmbeddingProvider(key, dimensions=settings.embedding_dimensions)


def create_llm_provider(settings: Settings) -> LLMProvider:
    """LLM_PROVIDER picks the chat model provider (ADR 0006)."""
    if settings.llm_provider == "gemini":
        return GeminiLLMProvider(
            settings.gemini_api_key.get_secret_value(),
            {
                "chat": settings.gemini_chat_model,
                "guardrail": settings.gemini_guardrail_model,
                "scope": settings.gemini_guardrail_model,  # ADR 0008
                "outfit": settings.gemini_chat_model,
                "draft": settings.gemini_chat_model,
            },
            timeout=settings.llm_timeout_seconds,
        )
    return OpenAILLMProvider(
        settings.openai_api_key.get_secret_value(),
        {
            "chat": settings.openai_chat_model,
            "guardrail": settings.openai_guardrail_model,
            "scope": settings.openai_guardrail_model,  # ADR 0008
            "outfit": settings.openai_chat_model,
            "draft": settings.openai_chat_model,  # reads the photos (UC18)
        },
        timeout=settings.llm_timeout_seconds,
        reasoning_effort=settings.openai_reasoning_effort,
        reasoning_effort_by_purpose={
            "guardrail": settings.openai_guardrail_reasoning_effort,
            "scope": settings.openai_scope_reasoning_effort,
        },
    )


def create_trace_store(settings: Settings) -> TraceStore:
    """Langfuse Cloud when both keys are set, else no tracing (plan D9)."""
    secret = settings.langfuse_secret_key.get_secret_value()
    if not (settings.langfuse_public_key and secret):
        return NullTraceStore()
    return LangfuseTraceStore(
        settings.langfuse_public_key,
        secret,
        settings.langfuse_base_url,
        LANGFUSE_ENVIRONMENTS[settings.env],
    )


def create_storage(settings: Settings) -> MinioStorage | None:
    """None until the MinIO keys are set."""
    secret = settings.minio_secret_key.get_secret_value()
    if not (settings.minio_access_key and secret):
        return None
    return MinioStorage(
        settings.minio_endpoint,
        settings.minio_access_key,
        secret,
        secure=settings.minio_secure,
        public_endpoint=settings.minio_public_endpoint,
    )


def create_person_detector(settings: Settings) -> MediaPipePersonDetector:
    path = Path(settings.person_model_path)
    if not path.is_absolute():
        path = SERVICE_DIR / path
    return MediaPipePersonDetector(path)


def create_image_moderator(settings: Settings) -> ImageModerator:
    """PHOTO_MODERATION (ADR 0014)."""
    if settings.photo_moderation == "off":
        logger.warning("Photo moderation is off: sensitive photos are accepted")
        return NoImageModerator()
    key = settings.openai_api_key.get_secret_value()
    if not key:
        return UnconfiguredImageModerator()
    return OpenAIImageModerator(key, settings.openai_moderation_model)


def create_tryon_provider(settings: Settings) -> TryOnProvider | None:
    """None until a real provider is chosen (roadmap track P, M9)."""
    return None


def create_realtime_provider(settings: Settings) -> RealtimeTryOnProvider | None:
    """None until a real provider is chosen (roadmap track P)."""
    return None


def tryon_callback_url(settings: Settings) -> str:
    return f"{settings.public_base_url.rstrip('/')}/ai/v1/webhooks/tryon"


def create_price_table(settings: Settings) -> PriceTable:
    tokens = {
        provider: TokenPrice(price[0], price[1])
        for provider, price in settings.ai_token_prices.items()
    }
    return PriceTable(tokens, settings.ai_unit_prices)


def create_cost_recorder(settings: Settings, uow_factory: Callable[[], UnitOfWork]) -> CostRecorder:
    return CostRecorder(SqlCostStore(uow_factory), create_price_table(settings))


__all__ = [
    "CoreApiClient",
    "EmbeddingProvider",
    "create_core",
    "create_cost_recorder",
    "create_embedder",
    "create_llm_provider",
    "create_person_detector",
    "create_price_table",
    "create_storage",
    "create_trace_store",
]
