"""Composition root: without a CoreApiClient chat is disabled (503), not broken."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from ai_service.core.checkpoint import psycopg_conninfo
from ai_service.main import create_app
from tests.conftest import build_settings


def test_chat_routes_answer_feature_disabled_without_core() -> None:
    with TestClient(create_app(build_settings()), raise_server_exceptions=False) as client:
        response = client.post("/ai/v1/chat/guest-sessions")
    assert response.status_code == 503
    assert response.json()["code"] == "FEATURE_DISABLED"


def test_checkpoint_conninfo_targets_schema_ai() -> None:
    url = "postgresql+asyncpg://mirra_ai:pw@127.0.0.1:5432/mirra"
    assert psycopg_conninfo(url) == (
        "postgresql://mirra_ai:pw@127.0.0.1:5432/mirra?options=-csearch_path%3Dai"
    )
    assert psycopg_conninfo(url + "?sslmode=disable").endswith(
        "?sslmode=disable&options=-csearch_path%3Dai"
    )


def test_send_is_an_async_generator_like_b6() -> None:
    # B6 4-1: send(...) AsyncIterator~ChatEvent~. The route primes the first event itself, so
    # pre-stream errors still become problem+json (see api/chat.py send_message).
    import inspect

    from ai_service.services.chat import ChatService

    assert inspect.isasyncgenfunction(ChatService.send)


def test_core_base_url_enables_chat_with_the_http_client() -> None:
    from ai_service.adapters.core_http import HttpCoreApiClient

    settings = build_settings(
        core_api_base_url="http://core.test", core_service_key="k", gemini_api_key="g"
    )
    with TestClient(create_app(settings)) as client:
        app = client.app
        assert isinstance(app.state.core, HttpCoreApiClient)
        assert app.state.chat_stack is not None  # built lazily: no DB touched yet


def test_chat_stays_disabled_without_an_embedding_key() -> None:
    settings = build_settings(core_api_base_url="http://core.test", gemini_api_key="")
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        response = client.post("/ai/v1/chat/guest-sessions")
    assert response.status_code == 503 and response.json()["code"] == "FEATURE_DISABLED"


def test_llm_provider_follows_settings() -> None:
    from ai_service.adapters.llm import GeminiLLMProvider, OpenAILLMProvider
    from ai_service.main import create_llm_provider

    openai = create_llm_provider(build_settings(llm_provider="openai", openai_api_key="sk"))
    assert isinstance(openai, OpenAILLMProvider)
    assert openai.chat_model("chat").model_name == "gpt-6-luna"  # default after the eval (ADR 0006)
    assert openai.chat_model("guardrail").model_name == "gpt-6-luna"
    gemini = create_llm_provider(build_settings(llm_provider="gemini", gemini_api_key="g"))
    assert isinstance(gemini, GeminiLLMProvider)


def test_old_shared_model_variable_is_ignored() -> None:
    # A stale CHAT_MODEL=gemini-... line in .env must not reach OpenAI.
    from ai_service.main import create_llm_provider

    settings = build_settings(openai_api_key="sk", chat_model="gemini-3.8-flash")
    assert create_llm_provider(settings).chat_model("chat").model_name == "gpt-6-luna"


def test_guardrail_reasoning_effort_comes_from_settings() -> None:
    from ai_service.main import create_llm_provider

    provider = create_llm_provider(build_settings(openai_api_key="sk"))
    assert provider.chat_model("guardrail").reasoning_effort == "none"
    # ADR 0008: the scope check uses the guardrail model with more reasoning.
    assert provider.chat_model("scope").model_name == "gpt-6-luna"
    assert provider.chat_model("scope").reasoning_effort == "low"


# ADR 0021 item 4: in C4 the signed-in chat opens to Customers; Staff and Admin wait for C7.


def _chat_client(settings) -> TestClient:
    from ai_service.api.actions import get_action_service
    from ai_service.api.chat import get_chat_service
    from ai_service.api.outfits import get_outfit_service

    app = create_app(settings)
    for dependency in (get_chat_service, get_action_service, get_outfit_service):
        app.dependency_overrides[dependency] = lambda: None  # a refusal never reaches it
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("role", ["STAFF", "ADMIN"])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/ai/v1/chat/conversations"),
        ("GET", "/ai/v1/chat/conversations"),
        ("POST", f"/ai/v1/chat/actions/{uuid4()}/confirm"),
        ("GET", f"/ai/v1/outfits/{uuid4()}"),
    ],
)
def test_staff_and_admin_cannot_chat_when_switched_off(
    settings, make_token, role, method, path
) -> None:
    closed = settings.model_copy(update={"chat_staff_enabled": False})
    headers = {"Authorization": f"Bearer {make_token(sub=str(uuid4()), role=role)}"}
    with _chat_client(closed) as client:
        response = client.request(method, path, headers=headers, json={})

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "FORBIDDEN"


def test_staff_chat_is_open_by_default(settings, make_token) -> None:
    """ADR 0042: the back office has its assistant screen."""
    assert settings.chat_staff_enabled is True
    headers = {"Authorization": f"Bearer {make_token(sub=str(uuid4()), role='STAFF')}"}
    with _chat_client(settings) as client:
        response = client.get("/ai/v1/chat/conversations", headers=headers)

    assert response.status_code != 403  # passes the gate; the stub service then fails
