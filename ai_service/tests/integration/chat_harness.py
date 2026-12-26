"""The chat API harness shared by the integration tests: real database, Redis and
checkpointer; scripted models and the fake core."""

from __future__ import annotations

import json
import random
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
from ai_service.api.actions import get_action_service
from ai_service.api.chat import get_chat_service
from ai_service.api.outfits import get_outfit_service
from ai_service.core.config import Settings
from ai_service.core.cost import CostRecorder, PriceTable
from ai_service.core.settings_provider import StaticSettings
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.access import AccessPolicy
from ai_service.domain.chat import ChatLimits
from ai_service.domain.guardrail import InputRules, OutputVerifier
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_llm import FakeChatModel, FakeLLMProvider
from ai_service.main import create_app
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.action import ActionService
from ai_service.services.chat import ChatService
from ai_service.services.outfit import OutfitService
from ai_service.services.search_index import SearchIndexService

BASE = "/ai/v1/chat"
TOKEN_MARKER = "secret-access-token-marker"


class Harness:
    def __init__(
        self,
        client: httpx.AsyncClient,
        model: FakeChatModel,
        make_token,
        scope: FakeChatModel | None = None,
        core: FakeCoreApiClient | None = None,
        guardrail: FakeChatModel | None = None,
        settings: StaticSettings | None = None,
    ) -> None:
        self.guardrail = guardrail
        self.settings = settings
        self.core = core
        self.scope = scope
        self.client = client
        self.model = model
        self._make_token = make_token

    def customer(self, sub: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._make_token(sub=sub or str(uuid.uuid4()))}"}

    async def guest(self) -> dict[str, str]:
        response = await self.client.post(f"{BASE}/guest-sessions")
        assert response.status_code == 201, response.text
        return {"X-Guest-Session": response.json()["guest_session_id"]}

    async def conversation(self, headers: dict[str, str], **context: str) -> str:
        body = {"context": context} if context else {}
        response = await self.client.post(f"{BASE}/conversations", json=body, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def send(self, conversation_id: str, headers: dict[str, str], content: str):
        return await self.client.post(
            f"{BASE}/conversations/{conversation_id}/messages",
            json={"content": content},
            headers=headers,
        )


def sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for frame in body.split("\n\n"):
        if not frame.strip():
            continue
        lines = dict(line.split(": ", 1) for line in frame.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


@pytest.fixture
async def harness(
    settings: Settings,
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    checkpointer: AsyncPostgresSaver,
    make_token: Callable[..., str],
) -> AsyncIterator[Harness]:
    async for key in redis.scan_iter("chat:*"):  # test Redis db only
        await redis.delete(key)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessionmaker)

    core = FakeCoreApiClient()
    embedder = FakeEmbeddingProvider(EMBEDDING_DIMENSIONS)
    costs = CostRecorder(SqlCostStore(uow_factory), PriceTable())
    app_settings = StaticSettings()  # core's runtime settings (B5 7-2)
    search = SearchIndexService(core, embedder, uow_factory, EMBEDDING_DIMENSIONS, costs)
    await search.reindex_all()

    model = FakeChatModel(responses=[])
    safe = AIMessage(content='{"label": "SAFE", "reason": "ok"}')
    in_scope = AIMessage(content='{"reason": "ok", "verdict": "in_scope"}')
    scope = FakeChatModel(responses=[], default=in_scope)
    guard_model = FakeChatModel(responses=[], default=safe)
    llm = FakeLLMProvider(
        {
            "chat": model,
            "guardrail": guard_model,
            "scope": scope,
        }
    )
    outfit_model = FakeChatModel(responses=[], default=AIMessage(content='{"sets": []}'))
    llm.models["outfit"] = outfit_model
    outfits = OutfitService(search, core, llm, uow_factory, costs=costs)
    prompts = PromptBuilder()
    guardrail = Guardrail(
        InputRules(load_injection_patterns()),
        InputClassifier(llm, load_classifier_prompt(), costs=costs),
        OutputVerifier(),
        prompts.static_text,
        ScopeClassifier(llm, load_scope_prompt()),
    )
    factory = AgentGraphFactory(
        llm,
        ToolRegistry(core, search, AccessPolicy(), outfits),
        prompts,
        checkpointer,
    )
    runner = AgentRunner(
        factory,
        guardrail,
        uow_factory=uow_factory,
        costs=costs,
        settings=app_settings,
    )
    actions = ActionService(uow_factory, runner)
    service = ChatService(
        uow_factory,
        redis,
        core,
        runner,
        limits=ChatLimits(guest_session=20, customer_daily=50, staff_daily=200),
        idle_days=7,
        guest_ttl_seconds=86_400,
        guest_sessions_per_ip_hour=10,
        settings=app_settings,
    )
    # The fake core serves the staff tools, so staff chat is open here (ADR 0021 item 4).
    app = create_app(settings.model_copy(update={"chat_staff_enabled": True}))
    app.dependency_overrides[get_outfit_service] = lambda: outfits
    app.dependency_overrides[get_chat_service] = lambda: service
    app.dependency_overrides[get_action_service] = lambda: actions
    ip = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"
    transport = httpx.ASGITransport(app=app, client=(ip, 5000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield Harness(client, model, make_token, scope, core, guard_model, app_settings)
