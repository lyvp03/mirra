"""CF-07 (without services): CORS in development only, and a limiter that cannot reach Redis lets
requests through."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from tests.conftest import build_settings

from core_api.core.telemetry import inject_trace_context, setup_telemetry
from core_api.main import create_app

WEB = "http://localhost:3000"
PREFLIGHT = {"Origin": WEB, "Access-Control-Request-Method": "POST"}


def test_cf07_the_dev_web_may_call_with_cookies() -> None:
    with TestClient(create_app(build_settings())) as client:
        response = client.options("/api/v1/anything", headers=PREFLIGHT)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cf07_another_origin_is_not_allowed() -> None:
    headers = PREFLIGHT | {"Origin": "https://evil.example"}
    with TestClient(create_app(build_settings())) as client:
        response = client.options("/api/v1/anything", headers=headers)

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("env", ["prod", "test"])
def test_cf07_no_cors_and_no_documents_outside_dev(env: str, signer) -> None:
    settings = build_settings(
        env=env, public_web_url="https://mirra.example", internal_service_key="k"
    )
    with TestClient(create_app(settings, signer=signer)) as client:
        preflight = client.options("/api/v1/anything", headers=PREFLIGHT)
        documents = client.get("/api/v1/openapi.json")

    assert "access-control-allow-origin" not in preflight.headers
    assert documents.status_code == 404


def test_cf07_requests_pass_when_the_limiter_cannot_count(caplog) -> None:
    settings = build_settings(rate_limit_per_minute=1, redis_url="redis://127.0.0.1:1/0")
    with TestClient(create_app(settings)) as client:
        statuses = [client.get("/api/v1/openapi.json").status_code for _ in range(3)]

    assert statuses == [200, 200, 200]
    assert "Rate limit unavailable" in caplog.text


def test_cf07_no_endpoint_means_no_tracing() -> None:
    assert setup_telemetry(build_settings(), "core-api") is None
    data: dict = {}
    inject_trace_context(data)
    assert data == {}
