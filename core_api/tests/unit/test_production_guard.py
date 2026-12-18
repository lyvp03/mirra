"""Production refuses the development secrets (plan C11 section 2): core never starts with
ENV=prod while a value from docker-compose.yml, .env.example or the Settings defaults is set."""

from __future__ import annotations

import logging

import pytest
from tests.conftest import PROD_VALUES, build_prod_settings, build_settings

from core_api.composition import check_no_dev_values, check_payment_gateway, dev_values_in
from core_api.core.config import Settings
from core_api.main import create_app

DEV_CASES = [
    ("DATABASE_URL", {"database_url": "postgresql+asyncpg://mirra_core:mirra_core_dev@db/mirra"}),
    ("DATABASE_URL", {"database_url": "postgresql+asyncpg://postgres:postgres_dev@db/mirra"}),
    (
        "BACKUP_DATABASE_URL",
        {"backup_database_url": "postgresql://mirra_backup:mirra_backup_dev@db/mirra"},
    ),
    ("BACKUP_DATABASE_URL", {"backup_database_url": "postgresql://postgres:postgres_dev@db/m"}),
    ("MINIO_SECRET_KEY", {"minio_secret_key": "mirra_minio_dev"}),
    ("BACKUP_S3_SECRET_KEY", {"backup_s3_secret_key": "mirra_minio_dev"}),
    ("INTERNAL_SERVICE_KEY", {"internal_service_key": "mirra_internal_dev"}),
    ("AI_SERVICE_KEY", {"ai_service_key": "mirra_ai_internal_dev"}),
    ("JWT_PRIVATE_KEY_PATH", {"jwt_private_key_path": "../.dev-keys/private.pem"}),
    ("JWT_PRIVATE_KEY_PATH", {"jwt_private_key_path": "/srv/mirra/.dev-keys/private.pem"}),
]


@pytest.mark.parametrize(("name", "override"), DEV_CASES)
def test_production_refuses_each_dev_value_and_names_it(name: str, override: dict) -> None:
    settings = build_prod_settings(**override)

    with pytest.raises(RuntimeError, match=f"ENV=prod with development values in {name}"):
        check_no_dev_values(settings)


def test_production_names_every_dev_value_at_once() -> None:
    settings = build_prod_settings(
        minio_secret_key="mirra_minio_dev",
        ai_service_key="mirra_ai_internal_dev",
        jwt_private_key_path="../.dev-keys/private.pem",
    )

    assert dev_values_in(settings) == ["MINIO_SECRET_KEY", "AI_SERVICE_KEY", "JWT_PRIVATE_KEY_PATH"]


def test_the_settings_defaults_are_all_dev_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production that forgets to set them never starts on the defaults."""
    for name in Settings.model_fields:  # CI sets DATABASE_URL and others for the whole job
        monkeypatch.delenv(name.upper(), raising=False)
    bare = Settings(_env_file=None, env="prod")

    assert dev_values_in(bare) == ["DATABASE_URL", "MINIO_SECRET_KEY", "JWT_PRIVATE_KEY_PATH"]


def test_a_configured_production_passes_and_its_secrets_never_print() -> None:
    settings = build_prod_settings(
        backup_database_url="postgresql://mirra_backup:nightly-secret@postgres:5432/mirra",
        backup_s3_secret_key="r2-secret",
        ai_service_key="ai-secret",
    )

    check_no_dev_values(settings)  # nothing raised
    with pytest.raises(RuntimeError) as caught:
        check_no_dev_values(build_prod_settings(minio_secret_key="mirra_minio_dev"))
    assert "mirra_minio_dev" not in str(caught.value)


def test_names_that_only_contain_a_dev_word_are_not_dev_values() -> None:
    settings = build_prod_settings(  # a user named like a dev password is not that password
        database_url="postgresql+asyncpg://mirra_core_dev:other@db/mirra",
        jwt_private_key_path="/srv/mirra/keys/dev-keys-rotated/private.pem",
    )

    assert dev_values_in(settings) == []


@pytest.mark.parametrize("env", ["dev", "test"])
def test_dev_and_test_keep_their_dev_values(env: str) -> None:
    check_no_dev_values(build_settings(env=env, minio_secret_key="mirra_minio_dev"))


def test_create_app_refuses_to_start(signer) -> None:
    settings = build_prod_settings(internal_service_key="mirra_internal_dev")

    with pytest.raises(RuntimeError, match="INTERNAL_SERVICE_KEY"):
        create_app(settings, signer=signer)


def test_the_fake_gateway_stays_a_warning(caplog) -> None:
    """ADR 0026 D1: unchanged by the guard."""
    settings = build_settings(**(PROD_VALUES | {"payment_gateway": "fake"}))

    with caplog.at_level(logging.WARNING, logger="core_api.composition"):
        check_payment_gateway(settings)
        check_no_dev_values(settings)

    assert "PAYMENT_GATEWAY=fake in production" in caplog.text
