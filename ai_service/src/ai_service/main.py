"""Composition root: builds the FastAPI app.

Run with: uv run uvicorn ai_service.main:create_app --factory --port 8001

Chat needs a CoreApiClient and an EmbeddingProvider. From settings: CORE_API_BASE_URL builds the
HttpCoreApiClient and GEMINI_API_KEY the Gemini embedder; without them chat routes answer
FEATURE_DISABLED. For development ai_service.eval.dev_app adds the fake providers, and the fake
core when CORE_API_BASE_URL is empty.
"""

from __future__ import annotations

import asyncio
import os
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.telemetry import TelemetryConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_settings import CoreSettingsProvider
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.image_fetcher import ImageFetcher
from ai_service.adapters.image_moderation import ImageModerator
from ai_service.adapters.llm import LLMProvider
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.trace_store import TraceStore
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.agent.graph import AgentGraphFactory
from ai_service.agent.guardrail import (
    Guardrail,
    InputClassifier,
    ScopeClassifier,
    load_classifier_prompt,
    load_injection_patterns,
    load_scope_prompt,
)
from ai_service.agent.prompt_builder import PromptBuilder
from ai_service.agent.runner import AgentRunner
from ai_service.agent.tools.registry import ToolRegistry
from ai_service.api import (
    actions,
    admin,
    chat,
    dev,
    health,
    internal,
    outfits,
    product_drafts,
    support,
    tryon,
    webcam,
    webhooks,
)
from ai_service.api.rate_limit import RateLimitMiddleware
from ai_service.composition import (
    create_core,
    create_cost_recorder,
    create_embedder,
    create_image_fetcher,
    create_image_moderator,
    create_llm_provider,
    create_person_detector,
    create_realtime_provider,
    create_storage,
    create_trace_store,
    create_tryon_provider,
)
from ai_service.core.checkpoint import (
    CheckpointPool,
    create_checkpoint_pool,
    ensure_compatible_loop,
)
from ai_service.core.config import Settings, ensure_production_ready
from ai_service.core.cost import CostGuard
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.errors import install_error_handlers
from ai_service.core.jobs import (
    RedisIdempotencyStore,
    RedisPubSubNotifier,
    RedisStreamPublisher,
)
from ai_service.core.logging import configure_logging
from ai_service.core.redis import create_consumer_redis, create_redis
from ai_service.core.security import JwksProvider
from ai_service.core.settings_provider import SettingsProvider, StaticSettings
from ai_service.core.telemetry import (
    instrument_engine,
    setup_telemetry,
    shutdown_telemetry,
)
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.access import AccessPolicy
from ai_service.domain.chat import ChatLimits
from ai_service.domain.guardrail import InputRules, OutputVerifier
from ai_service.domain.images import ImageValidator, PersonDetector
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.action import ActionService
from ai_service.services.chat import ChatService
from ai_service.services.outfit import OutfitService
from ai_service.services.product_draft import ProductDraftService
from ai_service.services.search_index import SearchIndexService
from ai_service.services.support import SupportService
from ai_service.services.trace import TraceService
from ai_service.services.tryon import TryOnConfig, TryOnJobDeps, TryOnService
from ai_service.services.tryon_results import TryOnResults
from ai_service.services.usage import UsageService
from ai_service.services.webcam import WebcamDeps, WebcamService
from ai_service.workers.settings_sync import SettingsConsumer

API_PREFIX = "/ai/v1"  # B5 4-1: public prefix of ai-service
INTERNAL_PREFIX = "/internal/v1"  # B5 4-3: called by core only
SETTINGS_BLOCK_MS = 5000


class ChatStack:
    """Builds the chat services on first use: opening the checkpoint pool and running the
    LangGraph `setup()` need the database, which plain unit tests and health checks do not."""

    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        redis: Redis,
        core: CoreApiClient,
        embedder: EmbeddingProvider,
        *,
        reindex_on_start: bool = False,
        trace_store: TraceStore,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._redis = redis
        self._core = core
        self._embedder = embedder
        self._reindex_on_start = reindex_on_start
        self._lock = asyncio.Lock()
        self._pool: CheckpointPool | None = None
        self._service: ChatService | None = None
        self._actions: ActionService | None = None
        self._outfits: OutfitService | None = None
        self.trace_store = trace_store
        self.settings_provider = CoreSettingsProvider(core, redis)
        self._llm: LLMProvider | None = None

    async def service(self) -> ChatService:
        if self._service is None:
            async with self._lock:
                if self._service is None:
                    self._service = await self._build()
        return self._service

    async def actions(self) -> ActionService:
        await self.service()  # builds both on first use
        assert self._actions is not None
        return self._actions

    async def outfits(self) -> OutfitService:
        await self.service()
        assert self._outfits is not None
        return self._outfits

    async def aclose(self) -> None:
        if self._llm is not None:
            await self._llm.aclose()
        if self._pool is not None:
            await self._pool.close()

    async def _build(self) -> ChatService:
        s = self._settings
        ensure_compatible_loop()
        self._pool = create_checkpoint_pool(s.database_url)
        await self._pool.open()
        checkpointer = AsyncPostgresSaver(self._pool)
        await checkpointer.setup()  # idempotent; creates the checkpoint tables in schema ai

        def uow_factory() -> SqlAlchemyUnitOfWork:
            return SqlAlchemyUnitOfWork(self._sessionmaker)

        costs = create_cost_recorder(s, uow_factory)
        settings = self.settings_provider
        search = SearchIndexService(
            self._core, self._embedder, uow_factory, s.embedding_dimensions, costs
        )
        if self._reindex_on_start:
            await search.reindex_all()
        llm = create_llm_provider(s)
        prompts = PromptBuilder()
        classifier = InputClassifier(llm, load_classifier_prompt(), costs=costs)
        guardrail = Guardrail(
            InputRules(load_injection_patterns()),
            classifier,
            OutputVerifier(),
            prompts.static_text,
            ScopeClassifier(llm, load_scope_prompt(), costs=costs),  # ADR 0008
        )
        # Open the classifier's connection now: the first call pays the TLS handshake, which
        # alone can exceed its 1.5 s budget. It never raises (B7 6-3 lets the message pass).
        await classifier.classify("xin chào")
        self._llm = llm
        self._outfits = OutfitService(search, self._core, llm, uow_factory, costs=costs)
        registry = ToolRegistry(self._core, search, AccessPolicy(), self._outfits)
        factory = AgentGraphFactory(llm, registry, prompts, checkpointer)
        runner = AgentRunner(
            factory,
            guardrail,
            self.trace_store,
            uow_factory,
            action_ttl=timedelta(minutes=s.chat_action_ttl_minutes),
            costs=costs,
            settings=settings,
        )
        self._actions = ActionService(uow_factory, runner)
        return ChatService(
            uow_factory,
            self._redis,
            self._core,
            runner,
            limits=ChatLimits(
                guest_session=s.chat_guest_session_limit,
                customer_daily=s.chat_customer_daily_limit,
                staff_daily=s.chat_staff_daily_limit,
            ),
            idle_days=s.chat_conversation_idle_days,
            guest_ttl_seconds=s.chat_guest_session_ttl_seconds,
            guest_sessions_per_ip_hour=s.chat_guest_sessions_per_ip_hour,
            settings=settings,
        )


def create_tryon_service(app: FastAPI, settings: Settings) -> TryOnService | None:
    """None (routes answer FEATURE_DISABLED) until MinIO is configured. Settings come from core
    when there is one, else the defaults. Jobs also need core and a try-on provider."""
    storage = app.state.storage or create_storage(settings)
    if storage is None:
        return None
    stack = app.state.chat_stack
    runtime: SettingsProvider = stack.settings_provider if stack else StaticSettings()

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(app.state.sessionmaker)

    if app.state.image_moderator is None:
        app.state.image_moderator = create_image_moderator(settings)
        app.state.owned_clients.append(app.state.image_moderator)
    return TryOnService(
        uow_factory,
        storage,
        ImageValidator(app.state.person_detector or create_person_detector(settings)),
        runtime,
        TryOnConfig(bucket=settings.minio_tryon_bucket),
        jobs=_tryon_jobs(app, settings, uow_factory, storage, runtime),
        moderator=app.state.image_moderator,
    )


def _tryon_jobs(
    app: FastAPI,
    settings: Settings,
    uow_factory: Callable[[], SqlAlchemyUnitOfWork],
    storage: ObjectStorage,
    runtime: SettingsProvider,
) -> TryOnJobDeps | None:
    core, provider = app.state.core, app.state.tryon_provider
    if core is None or provider is None:
        return None
    notifier = RedisPubSubNotifier(app.state.redis)
    costs = create_cost_recorder(settings, uow_factory)
    return TryOnJobDeps(
        core=core,
        provider=provider,
        queue=RedisStreamPublisher(app.state.redis),
        notifier=notifier,
        idempotency=RedisIdempotencyStore(app.state.redis),
        guard=CostGuard(SqlCostStore(uow_factory), runtime),
        results=TryOnResults(
            uow_factory,
            storage,
            notifier,
            costs,
            bucket=settings.minio_tryon_bucket,
            provider_id=provider.model_id,
        ),
    )


def create_webcam_service(app: FastAPI, settings: Settings) -> WebcamService | None:
    """None (routes answer FEATURE_DISABLED) without MinIO, core or a realtime provider."""
    storage = app.state.storage or create_storage(settings)
    core, provider = app.state.core, app.state.realtime_provider
    if storage is None or core is None or provider is None:
        return None
    stack = app.state.chat_stack
    runtime: SettingsProvider = stack.settings_provider if stack else StaticSettings()

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(app.state.sessionmaker)

    if app.state.image_fetcher is None:
        app.state.image_fetcher = create_image_fetcher(settings)
        app.state.owned_clients.append(app.state.image_fetcher)
    return WebcamService(
        WebcamDeps(
            uow_factory,
            core,
            provider,
            app.state.image_fetcher,
            storage,
            runtime,
            create_cost_recorder(settings, uow_factory),
            CostGuard(SqlCostStore(uow_factory), runtime),
            ImageValidator(app.state.person_detector or create_person_detector(settings)),
            bucket=settings.minio_tryon_bucket,
        )
    )


def create_product_draft_service(
    app: FastAPI, settings: Settings, llm: LLMProvider
) -> ProductDraftService | None:
    """None (the route answers FEATURE_DISABLED) without core."""
    if app.state.core is None:
        return None
    stack = app.state.chat_stack
    runtime: SettingsProvider = stack.settings_provider if stack else StaticSettings()

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(app.state.sessionmaker)

    return ProductDraftService(
        llm,
        app.state.core,
        create_cost_recorder(settings, uow_factory),
        CostGuard(SqlCostStore(uow_factory), runtime),
        ImageValidator(app.state.person_detector or create_person_detector(settings)),
    )


def _create_reporting_services(app: FastAPI, trace_store: TraceStore) -> None:
    """Trace viewer and usage summary (UC28, UC26): they only need the database."""
    stack = app.state.chat_stack
    runtime: SettingsProvider = stack.settings_provider if stack else StaticSettings()

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(app.state.sessionmaker)

    app.state.trace_service = TraceService(uow_factory, trace_store)
    app.state.support_service = SupportService(uow_factory)
    app.state.usage_service = UsageService(
        uow_factory, CostGuard(SqlCostStore(uow_factory), runtime)
    )


def _listen_for_settings(app: FastAPI, settings: Settings) -> tuple[asyncio.Task, Redis] | None:
    """Drop the cached settings when core says they changed (B5 6-2, group `ai-service`)."""
    if app.state.chat_stack is None:
        return None
    client = create_consumer_redis(settings, block_ms=SETTINGS_BLOCK_MS)
    consumer = SettingsConsumer(
        client,
        f"{socket.gethostname()}-{os.getpid()}",
        app.state.chat_stack.settings_provider,
        group="ai-service",
        block_ms=SETTINGS_BLOCK_MS,
    )
    return asyncio.create_task(consumer.run()), client


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings)
    instrument_engine(engine)
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    app.state.redis = create_redis(settings)
    app.state.chat_stack = None
    trace_store = create_trace_store(settings)
    if app.state.core is not None and app.state.embedder is not None:
        app.state.chat_stack = ChatStack(
            settings,
            app.state.sessionmaker,
            app.state.redis,
            app.state.core,
            app.state.embedder,
            reindex_on_start=app.state.reindex_on_start,
            trace_store=trace_store,
        )
    app.state.tryon_service = create_tryon_service(app, settings)
    app.state.webcam_service = create_webcam_service(app, settings)
    draft_llm = create_llm_provider(settings)  # builds no model until first used
    app.state.product_draft_service = create_product_draft_service(app, settings, draft_llm)
    _create_reporting_services(app, trace_store)
    listener = _listen_for_settings(app, settings)
    try:
        yield
    finally:
        if listener is not None:
            task, client = listener
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await client.aclose()
        if app.state.chat_stack is not None:
            await app.state.chat_stack.aclose()
        await draft_llm.aclose()
        trace_store.shutdown()  # sends buffered traces
        for client in app.state.owned_clients:  # clients create_app built from settings
            await client.aclose()
        await app.state.redis.aclose()
        await engine.dispose()
        shutdown_telemetry()  # sends buffered spans


def _telemetry_config(provider: TracerProvider | None) -> TelemetryConfig:
    """FastAPI's request spans, into our provider only (core.telemetry)."""
    if provider is None:
        return {"tracing": False, "metrics": False, "logs": False}
    return {
        "tracer_provider": provider,
        "metrics": False,
        "logs": False,
        "operation_spans": False,
        "exclude": lambda scope: scope.get("path") == "/health",
    }


def create_app(
    settings: Settings | None = None,
    *,
    core: CoreApiClient | None = None,
    embedder: EmbeddingProvider | None = None,
    reindex_on_start: bool = False,
    storage: ObjectStorage | None = None,
    person_detector: PersonDetector | None = None,
    tryon_provider: TryOnProvider | None = None,
    realtime_provider: RealtimeTryOnProvider | None = None,
    image_fetcher: ImageFetcher | None = None,
    span_exporter: SpanExporter | None = None,
    image_moderator: ImageModerator | None = None,
) -> FastAPI:
    settings = settings or Settings()
    ensure_production_ready(settings)
    configure_logging(settings.log_level)
    is_dev = settings.env == "dev"

    tracing = setup_telemetry(settings, "ai-service", span_exporter)
    app = FastAPI(
        title="Mirra ai_service",
        telemetry=_telemetry_config(tracing),
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if is_dev else None,
        openapi_url=f"{API_PREFIX}/openapi.json" if is_dev else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.owned_clients = []
    if core is None and (core := create_core(settings)) is not None:
        app.state.owned_clients.append(core)
    if embedder is None and (embedder := create_embedder(settings)) is not None:
        app.state.owned_clients.append(embedder)
    app.state.core = core
    app.state.embedder = embedder
    app.state.reindex_on_start = reindex_on_start
    app.state.storage = storage
    app.state.person_detector = person_detector
    if tryon_provider is None and (tryon_provider := create_tryon_provider(settings)):
        app.state.owned_clients.append(tryon_provider)
    if realtime_provider is None and (
        realtime_provider := create_realtime_provider(settings, storage or create_storage(settings))
    ):
        app.state.owned_clients.append(realtime_provider)
    app.state.tryon_provider = tryon_provider
    app.state.realtime_provider = realtime_provider
    app.state.image_fetcher = image_fetcher
    app.state.image_moderator = image_moderator
    app.state.jwks_provider = JwksProvider(
        settings.jwks_url,
        cache_ttl=settings.jwks_cache_ttl_seconds,
        min_refresh_interval=settings.jwks_min_refresh_seconds,
        timeout=settings.jwks_timeout_seconds,
    )
    install_error_handlers(app, settings.error_type_base_url)
    if settings.rate_limit_per_minute:
        app.add_middleware(
            RateLimitMiddleware,
            prefix=API_PREFIX,
            per_minute=settings.rate_limit_per_minute,
            error_type_base_url=settings.error_type_base_url,
        )
    if is_dev:
        # Added last, so it wraps the limiter: the browser can read a 429 too.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.web_origin],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["Retry-After"],
        )

    app.include_router(health.router)
    app.include_router(chat.router, prefix=API_PREFIX)
    app.include_router(actions.router, prefix=API_PREFIX)
    app.include_router(outfits.router, prefix=API_PREFIX)
    app.include_router(tryon.router, prefix=API_PREFIX)
    app.include_router(webhooks.router, prefix=API_PREFIX)
    app.include_router(webcam.router, prefix=API_PREFIX)
    app.include_router(product_drafts.router, prefix=API_PREFIX)
    app.include_router(admin.router, prefix=API_PREFIX)
    app.include_router(support.router, prefix=API_PREFIX)
    app.include_router(internal.router, prefix=INTERNAL_PREFIX)
    if is_dev:
        app.include_router(dev.router, prefix=API_PREFIX)
    return app
