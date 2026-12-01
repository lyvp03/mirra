"""Shared fixtures: settings, app and HTTP client."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core_api.core.config import Settings
from core_api.main import create_app

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://mirra_core:mirra_core_dev@127.0.0.1:5432/mirra_test",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/14")


def build_settings(**overrides) -> Settings:
    values = {
        "env": "dev",
        "database_url": TEST_DATABASE_URL,
        "redis_url": TEST_REDIS_URL,
        "error_type_base_url": "https://mirra.example/errors",
        "rate_limit_per_minute": 0,  # tests share one IP; the limit tests turn it on
        "otel_exporter_otlp_endpoint": "",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings() -> Settings:
    return build_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def pytest_asyncio_loop_factories(config, item):
    # asyncpg works on both loops; the selector loop matches ai_service and avoids proactor
    # shutdown noise on Windows.
    if sys.platform == "win32":
        return {"selector": asyncio.SelectorEventLoop}
    return {"default": asyncio.new_event_loop}
