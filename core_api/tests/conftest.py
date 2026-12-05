"""Shared fixtures: settings, app and HTTP client."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core_api.core.config import Settings
from core_api.core.security import Rs256Signer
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
        "auth_rate_limit_per_minute": 0,
        "jwt_private_key_path": "no-key",  # tests pass a signer or a temporary key
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# What a configured production has instead of the development values core refuses there
# (composition.check_no_dev_values). The tests never connect with them.
PROD_VALUES = {
    "env": "prod",
    "public_web_url": "https://mirra.example",
    "database_url": "postgresql+asyncpg://mirra_core:prod-secret@postgres:5432/mirra",
    "minio_secret_key": "prod-minio-secret",
    "internal_service_key": "k",
    "jwt_private_key_path": "/run/secrets/jwt/private.pem",
}


def build_prod_settings(**overrides) -> Settings:
    return build_settings(**(PROD_VALUES | overrides))


@pytest.fixture(scope="session")
def signing_key_pem() -> bytes:
    return new_key_pem()


def new_key_pem() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@pytest.fixture
def signer(signing_key_pem: bytes) -> Rs256Signer:
    return Rs256Signer(signing_key_pem)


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
