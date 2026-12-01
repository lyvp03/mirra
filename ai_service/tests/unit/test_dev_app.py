"""`python -m ai_service.eval.dev_app` picks a loop psycopg can use (assistant plan D2, Windows)."""

from __future__ import annotations

import asyncio

import pytest

from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.adapters.image_fetcher import HttpImageFetcher
from ai_service.eval import dev_app, dev_worker
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import FakeImageFetcher, FakeRealtimeProvider, FakeTryOnProvider
from tests.conftest import build_settings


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


# --------------------------------------------------------------- which core the dev start uses
# AOC-21 (docs/plans/c3-agent-on-core.md section 3): the real one when CORE_API_BASE_URL is set.

REAL = {"core_api_base_url": "http://core.test", "core_service_key": "k"}
# Whatever the shell exports: no core, no paid model.
OFFLINE = {"core_api_base_url": "", "gemini_api_key": "", "openai_api_key": ""}
MINIO = {"minio_access_key": "test", "minio_secret_key": "test-secret"}


def build_dev_app(monkeypatch: pytest.MonkeyPatch, **overrides):
    settings = build_settings(**(OFFLINE | overrides))
    monkeypatch.setattr(dev_app, "Settings", lambda: settings)
    return dev_app.create_dev_app()


def test_aoc21_dev_app_without_a_core_url_serves_the_fake(monkeypatch) -> None:
    app = build_dev_app(monkeypatch)

    assert isinstance(app.state.core, FakeCoreApiClient)
    assert isinstance(app.state.image_fetcher, FakeImageFetcher)
    assert app.state.reindex_on_start is True
    assert isinstance(app.state.tryon_provider, FakeTryOnProvider)
    assert isinstance(app.state.realtime_provider, FakeRealtimeProvider)


def test_aoc21_dev_app_with_a_core_url_uses_the_real_core(monkeypatch) -> None:
    app = build_dev_app(monkeypatch, **REAL)

    core, fetcher = app.state.core, app.state.image_fetcher
    assert isinstance(core, HttpCoreApiClient)
    assert isinstance(fetcher, HttpImageFetcher)  # real photo addresses
    assert app.state.reindex_on_start is False  # 213 documents must not block the first chat
    assert isinstance(app.state.tryon_provider, FakeTryOnProvider)  # no real one yet
    assert isinstance(app.state.realtime_provider, FakeRealtimeProvider)
    assert core in app.state.owned_clients and fetcher in app.state.owned_clients  # closed


def start_dev_worker(monkeypatch: pytest.MonkeyPatch, **overrides) -> dict:
    started: dict = {}

    def record(argv=None, **adapters) -> int:
        started.update(adapters, argv=argv)
        return 0

    settings = build_settings(**(OFFLINE | MINIO | overrides))
    monkeypatch.setattr(dev_worker, "Settings", lambda: settings)
    monkeypatch.setattr(dev_worker, "main", record)
    assert dev_worker.run(["reindex"]) == 0
    return started


def test_aoc21_dev_worker_without_a_core_url_uses_the_fake(monkeypatch) -> None:
    started = start_dev_worker(monkeypatch)

    assert started["argv"] == ["reindex"]
    assert isinstance(started["core"], FakeCoreApiClient)
    assert isinstance(started["tryon"].fetcher, FakeImageFetcher)
    assert isinstance(started["tryon"].provider, FakeTryOnProvider)
    assert isinstance(started["realtime"], FakeRealtimeProvider)
    assert isinstance(started["embedder"], FakeEmbeddingProvider)  # no Gemini key


def test_aoc21_dev_worker_with_a_core_url_uses_the_real_core(monkeypatch) -> None:
    started = start_dev_worker(monkeypatch, **REAL)

    assert isinstance(started["core"], HttpCoreApiClient)
    assert isinstance(started["tryon"].fetcher, HttpImageFetcher)
    assert isinstance(started["tryon"].provider, FakeTryOnProvider)
    assert isinstance(started["realtime"], FakeRealtimeProvider)
