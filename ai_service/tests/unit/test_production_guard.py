"""ENV=prod refuses the development secrets of docker-compose.yml (plan C11 section 2)."""

from __future__ import annotations

import pytest

from ai_service.core.config import dev_values_in, ensure_production_ready
from ai_service.main import create_app
from ai_service.workers.app import main as worker_main
from tests.conftest import build_settings

REAL = {
    "env": "prod",
    "database_url": "postgresql+asyncpg://mirra_ai:s3cret-db@postgres:5432/mirra",
    "minio_secret_key": "s3cret-minio",
    "core_service_key": "s3cret-core",
    "internal_service_key": "s3cret-ai",
    "jwks_url": "https://shop.example/api/v1/.well-known/jwks.json",
}


def prod(**overrides):
    return build_settings(**(REAL | overrides))


def test_real_secrets_pass() -> None:
    settings = prod()

    assert dev_values_in(settings) == []
    ensure_production_ready(settings)


@pytest.mark.parametrize(
    ("override", "variable"),
    [
        (
            {"database_url": "postgresql+asyncpg://mirra_ai:mirra_ai_dev@postgres:5432/mirra"},
            "DATABASE_URL",
        ),
        ({"minio_secret_key": "mirra_minio_dev"}, "MINIO_SECRET_KEY"),
        ({"core_service_key": "mirra_internal_dev"}, "CORE_SERVICE_KEY"),
        ({"internal_service_key": "mirra_ai_internal_dev"}, "INTERNAL_SERVICE_KEY"),
        ({"jwks_url": "file:///srv/mirra/.dev-keys/jwks.json"}, "JWKS_URL"),
    ],
)
def test_each_dev_value_is_named(override: dict[str, str], variable: str) -> None:
    with pytest.raises(RuntimeError, match=rf"ENV=prod with development values in {variable}:"):
        ensure_production_ready(prod(**override))


def test_every_dev_value_is_listed_at_once() -> None:
    settings = build_settings(
        env="prod",
        database_url="postgresql+asyncpg://mirra_ai:mirra_ai_dev@127.0.0.1:5432/mirra",
        minio_secret_key="mirra_minio_dev",
        core_service_key="mirra_internal_dev",
        internal_service_key="mirra_ai_internal_dev",
        jwks_url="file:///D:/mirra/.dev-keys/jwks.json",
    )

    assert dev_values_in(settings) == [
        "DATABASE_URL",
        "MINIO_SECRET_KEY",
        "CORE_SERVICE_KEY",
        "INTERNAL_SERVICE_KEY",
        "JWKS_URL",
    ]


@pytest.mark.parametrize("env", ["dev", "test"])
def test_dev_values_are_fine_outside_production(env: str) -> None:
    settings = build_settings(
        env=env, minio_secret_key="mirra_minio_dev", jwks_url="file:///tmp/jwks.json"
    )

    ensure_production_ready(settings)  # no error


def test_the_application_refuses_to_start() -> None:
    with pytest.raises(RuntimeError, match="CORE_SERVICE_KEY"):
        create_app(prod(core_service_key="mirra_internal_dev"))


def test_the_worker_refuses_to_start(monkeypatch) -> None:
    monkeypatch.setattr("ai_service.workers.app.Settings", lambda: prod(jwks_url="file:///k"))

    with pytest.raises(RuntimeError, match="JWKS_URL"):
        worker_main(["reindex"])
