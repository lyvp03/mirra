"""Scripted chat model for tests (never a real LLM, ai_service/CLAUDE.md).

FakeChatModel returns its `responses` in order; an Exception in the list is raised instead. It
streams content word by word, so LangGraph's "messages" stream mode sees tokens, then emits the
tool calls as tool_call_chunks, as real providers do. Each call is recorded in `calls` with the
messages sent and the tools bound (None when called without tools).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from pydantic import Field

from ai_service.adapters.llm import LLMProvider


class FakeChatModel(BaseChatModel):
    responses: list[Any]
    calls: list[dict[str, Any]] = Field(default_factory=list)
    default: AIMessage | None = None  # returned once `responses` is used up (e.g. a classifier)

    @property
    def _llm_type(self) -> str:
        return "fake-chat"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable[Any, AIMessage]:
        return self.bind(tools=list(tools), **kwargs)

    def _next(self, messages: list[BaseMessage], kwargs: dict[str, Any]) -> AIMessage:
        self.calls.append({"messages": list(messages), "tools": kwargs.get("tools")})
        if not self.responses:
            if self.default is not None:
                return self.default
            raise AssertionError("FakeChatModel ran out of scripted responses")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages, kwargs))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        message = self._next(messages, kwargs)
        for token in (t for t in re.split(r"(\s)", str(message.content)) if t):
            chunk = ChatGenerationChunk(message=AIMessageChunk(content=token))
            if run_manager:
                run_manager.on_llm_new_token(token, chunk=chunk)
            yield chunk
        if message.usage_metadata:
            usage = AIMessageChunk(content="", usage_metadata=message.usage_metadata)
            yield ChatGenerationChunk(message=usage)
        if message.tool_calls:
            tool_call_chunks = [
                {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                for i, c in enumerate(message.tool_calls)
            ]
            yield ChatGenerationChunk(
                message=AIMessageChunk(content="", tool_call_chunks=tool_call_chunks)
            )


class FakeLLMProvider(LLMProvider):
    def __init__(self, models: dict[str, BaseChatModel]) -> None:
        self._models = models

    def chat_model(self, purpose: str) -> BaseChatModel:
        if purpose not in self._models:
            raise ValueError(f"No model configured for purpose {purpose!r}")
        return self._models[purpose]

    def model_id(self, purpose: str) -> str:
        return f"fake:{purpose}"
