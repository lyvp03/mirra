"""CORS for the web in development only (B5 1-1)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai_service.main import create_app
from tests.conftest import TEST_DATABASE_URL, build_settings

WEB = "http://localhost:3000"
PREFLIGHT = {"Origin": WEB, "Access-Control-Request-Method": "POST"}
PATH = "/ai/v1/chat/conversations"
PROD_DATABASE_URL = "postgresql+asyncpg://mirra_ai:not-the-dev-one@127.0.0.1:5432/mirra_test"


def test_the_dev_web_may_call() -> None:
    with TestClient(create_app(build_settings())) as client:
        response = client.options(PATH, headers=PREFLIGHT)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB
    assert response.headers["access-control-allow-credentials"] == "true"


@pytest.mark.parametrize(
    ("env", "origin"), [("dev", "https://evil.example"), ("prod", WEB), ("test", WEB)]
)
def test_nobody_else_may(env: str, origin: str) -> None:
    # Production refuses the dev database password (test_production_guard); this preflight
    # never reaches the database.
    url = PROD_DATABASE_URL if env == "prod" else TEST_DATABASE_URL
    with TestClient(create_app(build_settings(env=env, database_url=url))) as client:
        response = client.options(PATH, headers=PREFLIGHT | {"Origin": origin})

    assert "access-control-allow-origin" not in response.headers
