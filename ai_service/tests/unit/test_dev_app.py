"""`python -m ai_service.eval.dev_app` picks a loop psycopg can use (assistant plan D2, Windows)."""

from __future__ import annotations

import asyncio

import pytest

from ai_service.eval import dev_app


def test_windows_gets_a_selector_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dev_app.sys, "platform", "win32")
    assert dev_app.loop_factory() is asyncio.SelectorEventLoop


def test_other_platforms_keep_the_default_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dev_app.sys, "platform", "linux")
    assert dev_app.loop_factory() is None


def test_server_config_points_at_the_dev_factory() -> None:
    config = dev_app.server_config(port=8123)
    assert config.app == "ai_service.eval.dev_app:create_dev_app"
    assert config.factory is True
    assert (config.host, config.port) == ("127.0.0.1", 8123)


# --------------------------------------------------------------------------- dev test UI routes


def make_dev_client(tmp_path):
    import sys

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from ai_service.eval.dev_routes import build_dev_router
    from tests.conftest import REPO_ROOT

    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import dev_keys

    dev_keys._ensure_keys(tmp_path, force=False)  # a throwaway key pair, never .dev-keys/
    app = FastAPI()
    app.include_router(build_dev_router(keys_dir=tmp_path))
    return TestClient(app), tmp_path


def test_chat_page_is_served(tmp_path) -> None:
    client, _ = make_dev_client(tmp_path)
    response = client.get("/dev/chat")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'const API = "/ai/v1/chat"' in response.text  # the page talks to the real chat API


def test_dev_token_has_the_requested_role_and_a_stable_user(tmp_path) -> None:
    import jwt

    client, _ = make_dev_client(tmp_path)
    first = client.post("/dev/token", json={"role": "STAFF"}).json()
    again = client.post("/dev/token", json={"role": "STAFF"}).json()
    claims = jwt.decode(first["token"], options={"verify_signature": False})
    assert claims["role"] == "STAFF" and claims["sub"] == first["user_id"]
    assert first["user_id"] == again["user_id"]  # same dev user per role: history stays together
    assert client.post("/dev/token", json={"role": "GUEST"}).status_code == 422  # guests: no JWT
