"""LLMProvider (B6 4-1): one chat model per purpose ("chat", "guardrail", later "outfit").

Two implementations, chosen by LLM_PROVIDER (docs/adr/0006-chat-llm-openai.md):
- OpenAILLMProvider (default): gpt-6-luna for every purpose, reasoning effort "low".
- GeminiLLMProvider: Gemini free tier (assistant plan D1, kept as an alternative).
Models are built lazily, so the service starts without a key; the first chat then fails with a
clear error. `max_retries=1` is B7 3-5: one retry, then LLM_UNAVAILABLE.

`bind_tools` is an addition to B6's interface: providers differ in what they accept. OpenAI takes
`parallel_tool_calls=False` (B7 3-1); Gemini has no such option, and the graph's `tools` node
runs only the first tool call either way.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

# httpx closes idle connections after 5 s by default; the guardrail classifier has 1.5 s, and a
# new TLS handshake made every call after a pause time out (found in the Langfuse trace audit).
KEEPALIVE_EXPIRY_S = 300


class LLMProvider(ABC):
    @abstractmethod
    def chat_model(self, purpose: str) -> BaseChatModel: ...

    def model_id(self, purpose: str) -> str:
        """`<provider>:<model>`, the key of cost records and prices."""
        return f"unknown:{purpose}"

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients (app shutdown)."""

    def bind_tools(
        self, purpose: str, tools: Sequence[dict[str, Any]]
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self.chat_model(purpose).bind_tools(tools)


class _CachedProvider(LLMProvider):
    key_name: str
    vendor: str

    def __init__(self, api_key: str, models: Mapping[str, str]) -> None:
        self._api_key = api_key
        self._models = dict(models)
        self._built: dict[str, BaseChatModel] = {}

    def model_id(self, purpose: str) -> str:
        return f"{self.vendor}:{self._models.get(purpose, purpose)}"

    def chat_model(self, purpose: str) -> BaseChatModel:
        if purpose not in self._models:
            raise ValueError(f"No model configured for purpose {purpose!r}")
        if not self._api_key:
            raise ValueError(f"{self.key_name} is empty")
        if purpose not in self._built:
            self._built[purpose] = self._build(purpose, self._models[purpose])
        return self._built[purpose]

    @abstractmethod
    def _build(self, purpose: str, model: str) -> BaseChatModel: ...


class OpenAILLMProvider(_CachedProvider):
    key_name = "OPENAI_API_KEY"
    vendor = "openai"

    def __init__(
        self,
        api_key: str,
        models: Mapping[str, str],
        *,
        timeout: float = 30.0,
        max_retries: int = 1,
        reasoning_effort: str | None = "low",
        reasoning_effort_by_purpose: Mapping[str, str | None] | None = None,
    ) -> None:
        super().__init__(api_key, models)
        self._timeout = timeout
        self._max_retries = max_retries
        self._reasoning_effort = reasoning_effort
        # Plan D7: the guardrail classifier has 1.5 s, so it does not reason ("none").
        self._effort_by_purpose = dict(reasoning_effort_by_purpose or {})
        self._http = httpx.AsyncClient(limits=httpx.Limits(keepalive_expiry=KEEPALIVE_EXPIRY_S))

    async def aclose(self) -> None:
        await self._http.aclose()

    def _build(self, purpose: str, model: str) -> BaseChatModel:
        # No temperature: GPT-5 reasoning models only accept the default.
        return ChatOpenAI(
            model=model,
            api_key=SecretStr(self._api_key),
            max_retries=self._max_retries,
            timeout=self._timeout,
            reasoning_effort=self._effort_by_purpose.get(purpose, self._reasoning_effort),
            http_async_client=self._http,
            stream_usage=True,  # token counts of streamed answers, for cost records
        )

    def bind_tools(
        self, purpose: str, tools: Sequence[dict[str, Any]]
    ) -> Runnable[LanguageModelInput, AIMessage]:
        model = self.chat_model(purpose)
        assert isinstance(model, ChatOpenAI)
        return model.bind_tools(tools, parallel_tool_calls=False)


class GeminiLLMProvider(_CachedProvider):
    key_name = "GEMINI_API_KEY"
    vendor = "gemini"

    def __init__(
        self,
        api_key: str,
        models: Mapping[str, str],
        *,
        timeout: float = 30.0,
        max_retries: int = 1,
    ) -> None:
        super().__init__(api_key, models)
        self._timeout = timeout
        self._max_retries = max_retries

    def _build(self, purpose: str, model: str) -> BaseChatModel:
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=SecretStr(self._api_key),
            max_retries=self._max_retries,
            timeout=self._timeout,
        )
