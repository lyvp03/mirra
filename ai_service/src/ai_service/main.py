"""Composition root: builds the FastAPI app.

Run with: uv run uvicorn ai_service.main:create_app --factory --port 8001

Chat needs a CoreApiClient and an EmbeddingProvider. From settings: CORE_API_BASE_URL builds the
HttpCoreApiClient and GEMINI_API_KEY the Gemini embedder; without them chat routes answer
FEATURE_DISABLED. Until core-api exists, ai_service.eval.dev_app wires the fake core for demos.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.gemini_embedding import GeminiEmbeddingProvider
from ai_service.adapters.llm import GeminiLLMProvider, LLMProvider, OpenAILLMProvider
from ai_service.adapters.trace_store import LangfuseTraceStore, NullTraceStore, TraceStore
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
from ai_service.api import actions, chat, dev, health
from ai_service.core.checkpoint import (
    CheckpointPool,
    create_checkpoint_pool,
    ensure_compatible_loop,
)
from ai_service.core.config import Settings
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.errors import install_error_handlers
from ai_service.core.logging import configure_logging
from ai_service.core.redis import create_redis
from ai_service.core.security import JwksProvider
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.access import AccessPolicy
from ai_service.domain.chat import ChatLimits
from ai_service.domain.guardrail import InputRules, OutputVerifier
from ai_service.services.action import ActionService
from ai_service.services.chat import ChatService
from ai_service.services.search_index import SearchIndexService

API_PREFIX = "/ai/v1"  # B5 4-1: public prefix of ai-service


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
        self.trace_store = create_trace_store(settings)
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

    async def aclose(self) -> None:
        self.trace_store.shutdown()  # sends buffered traces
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

        search = SearchIndexService(self._core, self._embedder, uow_factory, s.embedding_dimensions)
        if self._reindex_on_start:
            await search.reindex_all()
        llm = create_llm_provider(s)
        prompts = PromptBuilder()
        classifier = InputClassifier(llm, load_classifier_prompt())
        guardrail = Guardrail(
            InputRules(load_injection_patterns()),
            classifier,
            OutputVerifier(),
            prompts.static_text,
            ScopeClassifier(llm, load_scope_prompt()),  # ADR 0008
        )
        # Open the classifier's connection now: the first call pays the TLS handshake, which
        # alone can exceed its 1.5 s budget. It never raises (B7 6-3 lets the message pass).
        await classifier.classify("xin chào")
        self._llm = llm
        factory = AgentGraphFactory(
            llm, ToolRegistry(self._core, search, AccessPolicy()), prompts, checkpointer
        )
        runner = AgentRunner(
            factory,
            guardrail,
            self.trace_store,
            uow_factory,
            action_ttl=timedelta(minutes=s.chat_action_ttl_minutes),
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
        )


def create_llm_provider(settings: Settings) -> LLMProvider:
    """LLM_PROVIDER picks the chat model provider (ADR 0006)."""
    if settings.llm_provider == "gemini":
        return GeminiLLMProvider(
            settings.gemini_api_key.get_secret_value(),
            {
                "chat": settings.gemini_chat_model,
                "guardrail": settings.gemini_guardrail_model,
                "scope": settings.gemini_guardrail_model,  # ADR 0008
            },
            timeout=settings.llm_timeout_seconds,
        )
    return OpenAILLMProvider(
        settings.openai_api_key.get_secret_value(),
        {
            "chat": settings.openai_chat_model,
            "guardrail": settings.openai_guardrail_model,
            "scope": settings.openai_guardrail_model,  # ADR 0008
        },
        timeout=settings.llm_timeout_seconds,
        reasoning_effort=settings.openai_reasoning_effort,
        reasoning_effort_by_purpose={
            "guardrail": settings.openai_guardrail_reasoning_effort,
            "scope": settings.openai_scope_reasoning_effort,
        },
    )


LANGFUSE_ENVIRONMENTS = {"dev": "development", "test": "test", "prod": "production"}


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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings)
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    app.state.redis = create_redis(settings)
    app.state.chat_stack = None
    if app.state.core is not None and app.state.embedder is not None:
        app.state.chat_stack = ChatStack(
            settings,
            app.state.sessionmaker,
            app.state.redis,
            app.state.core,
            app.state.embedder,
            reindex_on_start=app.state.reindex_on_start,
        )
    try:
        yield
    finally:
        if app.state.chat_stack is not None:
            await app.state.chat_stack.aclose()
        for client in app.state.owned_clients:  # clients create_app built from settings
            await client.aclose()
        await app.state.redis.aclose()
        await engine.dispose()


def create_app(
    settings: Settings | None = None,
    *,
    core: CoreApiClient | None = None,
    embedder: EmbeddingProvider | None = None,
    reindex_on_start: bool = False,
) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    is_dev = settings.env == "dev"

    app = FastAPI(
        title="Mirra ai_service",
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if is_dev else None,
        openapi_url=f"{API_PREFIX}/openapi.json" if is_dev else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.owned_clients = []
    if core is None and settings.core_api_base_url:
        core = HttpCoreApiClient(
            settings.core_api_base_url,
            settings.core_service_key.get_secret_value(),
            timeout=settings.core_api_timeout_seconds,
        )
        app.state.owned_clients.append(core)
    gemini_key = settings.gemini_api_key.get_secret_value()
    if embedder is None and gemini_key:
        embedder = GeminiEmbeddingProvider(gemini_key, dimensions=settings.embedding_dimensions)
        app.state.owned_clients.append(embedder)
    app.state.core = core
    app.state.embedder = embedder
    app.state.reindex_on_start = reindex_on_start
    app.state.jwks_provider = JwksProvider(
        settings.jwks_url,
        cache_ttl=settings.jwks_cache_ttl_seconds,
        min_refresh_interval=settings.jwks_min_refresh_seconds,
        timeout=settings.jwks_timeout_seconds,
    )
    install_error_handlers(app, settings.error_type_base_url)

    app.include_router(health.router)
    app.include_router(chat.router, prefix=API_PREFIX)
    app.include_router(actions.router, prefix=API_PREFIX)
    if is_dev:
        app.include_router(dev.router, prefix=API_PREFIX)
    return app
