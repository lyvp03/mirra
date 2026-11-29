"""GeminiLLMProvider (plan D1): model per purpose, one retry, never a network call here."""

from __future__ import annotations

import pytest
from langchain_google_genai import ChatGoogleGenerativeAI

from ai_service.adapters.llm import GeminiLLMProvider, LLMProvider

MODELS = {"chat": "gemini-3.8-flash", "guardrail": "gemini-3.5-flash-lite"}


def test_model_per_purpose_with_one_retry() -> None:
    provider = GeminiLLMProvider("test-key", MODELS, timeout=12.0)
    assert isinstance(provider, LLMProvider)
    chat = provider.chat_model("chat")
    assert isinstance(chat, ChatGoogleGenerativeAI)
    assert chat.model.removeprefix("models/") == "gemini-3.8-flash"
    assert chat.max_retries == 1  # B7 3-5: one retry, then LLM_UNAVAILABLE
    assert provider.chat_model("guardrail").model.removeprefix("models/") == "gemini-3.5-flash-lite"
    assert provider.chat_model("chat") is chat  # built once per purpose


def test_unknown_purpose_is_rejected() -> None:
    with pytest.raises(ValueError, match="outfit"):
        GeminiLLMProvider("test-key", MODELS).chat_model("outfit")


def test_missing_key_fails_only_when_a_model_is_needed() -> None:
    provider = GeminiLLMProvider("", MODELS)  # the app can start without a key
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        provider.chat_model("chat")


# --------------------------------------------------------------------------- OpenAI (ADR 0006)

OPENAI_MODELS = {"chat": "gpt-5-nano", "guardrail": "gpt-5-nano"}
TOOL = {
    "type": "function",
    "function": {"name": "t", "description": "d", "parameters": {"type": "object"}},
}


def test_openai_model_per_purpose_with_one_retry_and_low_reasoning() -> None:
    from langchain_openai import ChatOpenAI

    from ai_service.adapters.llm import OpenAILLMProvider

    provider = OpenAILLMProvider("sk-test", OPENAI_MODELS, timeout=12.0, reasoning_effort="low")
    chat = provider.chat_model("chat")
    assert isinstance(chat, ChatOpenAI)
    assert chat.model_name == "gpt-5-nano"
    assert chat.max_retries == 1  # B7 3-5
    assert chat.reasoning_effort == "low"
    assert provider.chat_model("chat") is chat


def test_openai_binds_tools_without_parallel_calls() -> None:
    # B7 3-1: parallel_tool_calls=False. OpenAI supports it, so it is sent.
    from ai_service.adapters.llm import OpenAILLMProvider

    bound = OpenAILLMProvider("sk-test", OPENAI_MODELS).bind_tools("chat", [TOOL])
    assert bound.kwargs["parallel_tool_calls"] is False
    assert bound.kwargs["tools"][0]["function"]["name"] == "t"


def test_gemini_binds_tools_without_the_unsupported_flag() -> None:
    bound = GeminiLLMProvider("test-key", MODELS).bind_tools("chat", [TOOL])
    assert "parallel_tool_calls" not in bound.kwargs  # Gemini has no such option


def test_openai_missing_key_fails_only_when_a_model_is_needed() -> None:
    from ai_service.adapters.llm import OpenAILLMProvider

    provider = OpenAILLMProvider("", OPENAI_MODELS)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        provider.chat_model("chat")


def test_openai_reasoning_effort_per_purpose() -> None:
    # Plan D7: the classifier has a 1.5 s budget, so it reasons "minimal"; chat keeps "low".
    from ai_service.adapters.llm import OpenAILLMProvider

    provider = OpenAILLMProvider(
        "sk-test",
        OPENAI_MODELS,
        reasoning_effort="low",
        reasoning_effort_by_purpose={"guardrail": "minimal"},
    )
    assert provider.chat_model("chat").reasoning_effort == "low"
    assert provider.chat_model("guardrail").reasoning_effort == "minimal"


def test_openai_models_share_one_keep_alive_client() -> None:
    # The classifier has 1.5 s: with httpx's default 5 s keep-alive every call after a pause
    # re-did the TLS handshake and timed out (found in the Langfuse trace audit).
    import httpx

    from ai_service.adapters.llm import KEEPALIVE_EXPIRY_S, OpenAILLMProvider

    provider = OpenAILLMProvider("sk-test", OPENAI_MODELS)
    chat, guardrail = provider.chat_model("chat"), provider.chat_model("guardrail")
    assert isinstance(chat.http_async_client, httpx.AsyncClient)
    assert chat.http_async_client is guardrail.http_async_client
    assert KEEPALIVE_EXPIRY_S >= 120
