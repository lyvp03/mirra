"""Builders shared by the API (`main`) and the worker (`workers.app`): the adapters and cross-
cutting services that depend only on settings. It imports neither `api` nor `workers`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.adapters.decart_realtime import DecartRealtimeProvider
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.fashn_tryon import FashnTryOnProvider
from ai_service.adapters.gemini_embedding import GeminiEmbeddingProvider
from ai_service.adapters.ikawn_realtime import IkawnRealtimeProvider
from ai_service.adapters.image_fetcher import HttpImageFetcher
from ai_service.adapters.image_moderation import (
    ImageModerator,
    NoImageModerator,
    OpenAIImageModerator,
    UnconfiguredImageModerator,
)
from ai_service.adapters.llm import GeminiLLMProvider, LLMProvider, OpenAILLMProvider
from ai_service.adapters.object_storage import MinioStorage, ObjectStorage
from ai_service.adapters.openai_tryon import OpenAITryOnProvider
from ai_service.adapters.person_detector import MediaPipePersonDetector
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.selfhost_realtime import SelfhostRealtimeProvider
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
    """The real core. None while CORE_API_BASE_URL is empty."""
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
        logger.warning("Tracing disabled: LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY is not set")
        return NullTraceStore()
    logger.info("Tracing to Langfuse at %s", settings.langfuse_base_url)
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
        public_secure=settings.minio_public_secure,
    )


def create_image_fetcher(settings: Settings) -> HttpImageFetcher:
    """Product photos are read from MINIO_ENDPOINT when their URLs name the public host: in the
    local compose stack that host is 127.0.0.1, the browser's view, not the container's."""
    public = settings.minio_public_endpoint
    if not public or public == settings.minio_endpoint:
        return HttpImageFetcher()
    secure = settings.minio_secure
    public_secure = secure if settings.minio_public_secure is None else settings.minio_public_secure
    origin = f"{'https' if public_secure else 'http'}://{public}/"
    return HttpImageFetcher(
        rewrites={origin: f"{'https' if secure else 'http'}://{settings.minio_endpoint}/"}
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
    """TRYON_PROVIDER=fashn with FASHN_API_KEY (ADR 0023), or openai with OPENAI_API_KEY (ADR
    0041); otherwise None, and try-on jobs answer FEATURE_DISABLED. FASHN refuses to start
    without the webhook secret: a callback nobody can check would let anyone finish a job."""
    if settings.tryon_provider == "openai":
        openai_key = settings.openai_api_key.get_secret_value()
        if not openai_key:
            logger.warning("TRYON_PROVIDER=openai without OPENAI_API_KEY: photo try-on is off")
            return None
        return OpenAITryOnProvider(
            openai_key, model=settings.openai_tryon_model, quality=settings.openai_tryon_quality
        )
    if settings.tryon_provider != "fashn":
        return None
    key = settings.fashn_api_key.get_secret_value()
    if not key:
        logger.warning("TRYON_PROVIDER=fashn without FASHN_API_KEY: photo try-on is off")
        return None
    secret = settings.fashn_webhook_secret.get_secret_value()
    if not secret:
        raise ValueError(
            "TRYON_PROVIDER=fashn needs FASHN_WEBHOOK_SECRET: FASHN does not sign webhooks, "
            "the secret in the callback URL is what keeps INVALID_SIGNATURE (B5 2-5)"
        )
    return FashnTryOnProvider(
        key, secret, base_url=settings.fashn_base_url, mode=settings.fashn_mode
    )


def create_realtime_provider(
    settings: Settings, storage: ObjectStorage | None
) -> RealtimeTryOnProvider | None:
    """REALTIME_PROVIDER=ikawn with IKAWN_API_KEY, or decart with DECART_API_KEY, and MinIO (the
    garment picture is handed to the browser by a presigned URL), or selfhost with its URL and
    key; otherwise None and the webcam is unavailable."""
    if settings.realtime_provider == "ikawn":
        return _ikawn_provider(settings, storage)
    if settings.realtime_provider == "selfhost":
        return _selfhost_provider(settings)
    if settings.realtime_provider != "decart":
        return None
    key = settings.decart_api_key.get_secret_value()
    if not key:
        logger.warning("REALTIME_PROVIDER=decart without DECART_API_KEY: webcam try-on is off")
        return None
    if storage is None:
        logger.warning("REALTIME_PROVIDER=decart without MinIO: webcam try-on is off")
        return None
    return DecartRealtimeProvider(
        key,
        storage,
        web_origin=settings.web_origin,
        bucket=settings.minio_tryon_bucket,
        base_url=settings.decart_base_url,
        token_seconds=settings.decart_token_seconds,
        tokens_path=settings.decart_tokens_path,
    )


def _ikawn_provider(
    settings: Settings, storage: ObjectStorage | None
) -> RealtimeTryOnProvider | None:
    key = settings.ikawn_api_key.get_secret_value()
    if not key:
        logger.warning("REALTIME_PROVIDER=ikawn without IKAWN_API_KEY: webcam try-on is off")
        return None
    if storage is None:
        logger.warning("REALTIME_PROVIDER=ikawn without MinIO: webcam try-on is off")
        return None
    return IkawnRealtimeProvider(
        key,
        storage,
        bucket=settings.minio_tryon_bucket,
        model=settings.ikawn_model,
        base_url=settings.ikawn_base_url,
    )


def _selfhost_provider(settings: Settings) -> RealtimeTryOnProvider | None:
    key = settings.selfhost_tryon_key.get_secret_value()
    if not settings.selfhost_tryon_url or not key:
        logger.warning(
            "REALTIME_PROVIDER=selfhost without SELFHOST_TRYON_URL and SELFHOST_TRYON_KEY: "
            "webcam try-on is off"
        )
        return None
    return SelfhostRealtimeProvider(
        settings.selfhost_tryon_url, key, frame_rate=settings.selfhost_tryon_fps
    )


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
    "create_realtime_provider",
    "create_storage",
    "create_trace_store",
    "create_tryon_provider",
]
