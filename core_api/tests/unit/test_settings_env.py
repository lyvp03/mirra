"""Settings from the environment: an empty `NAME=` (as the env examples and compose pass them)
means "not set" for every field that is not text (plan C11 section 2)."""

from __future__ import annotations

import pytest

from core_api.core.config import Settings
from core_api.core.storage import MinioStorage


def settings_from(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_an_empty_minio_public_secure_follows_minio_secure(monkeypatch) -> None:
    settings = settings_from(monkeypatch, MINIO_PUBLIC_SECURE="", MINIO_SECURE="true")

    assert settings.minio_public_secure is None
    storage = MinioStorage(
        "minio:9000",
        "k",
        "s",
        secure=settings.minio_secure,
        public_endpoint="media.mirra.example",
        public_secure=settings.minio_public_secure,
    )
    assert storage.public_url("products", "a.webp") == "https://media.mirra.example/products/a.webp"


def test_a_set_minio_public_secure_wins(monkeypatch) -> None:
    settings = settings_from(monkeypatch, MINIO_PUBLIC_SECURE="true", MINIO_SECURE="false")

    assert (settings.minio_public_secure, settings.minio_secure) == (True, False)


@pytest.mark.parametrize(
    ("name", "field", "default"),
    [
        ("MINIO_SECURE", "minio_secure", False),
        ("SMTP_PORT", "smtp_port", 587),
        ("SMTP_STARTTLS", "smtp_starttls", True),
        ("ORDER_EXPIRY_ENABLED", "order_expiry_enabled", True),
        ("RATE_LIMIT_PER_MINUTE", "rate_limit_per_minute", 300),
        ("AUTH_RATE_LIMIT_PER_MINUTE", "auth_rate_limit_per_minute", 20),
        ("HEALTH_TIMEOUT_SECONDS", "health_timeout_seconds", 2.0),
        ("BACKUP_S3_SECURE", "backup_s3_secure", True),
        ("BACKUP_KEEP", "backup_keep", 7),
        ("PAYMENT_GATEWAY", "payment_gateway", "fake"),
        ("ENV", "env", "prod"),  # the safe default
        ("JWT_PREVIOUS_PUBLIC_KEY_PATHS", "jwt_previous_public_key_paths", []),
    ],
)
def test_an_empty_value_takes_the_default(monkeypatch, name: str, field: str, default) -> None:
    assert getattr(settings_from(monkeypatch, **{name: ""}), field) == default


def test_empty_text_stays_empty(monkeypatch) -> None:
    """Text keeps its empty value, so `OTEL_EXPORTER_OTLP_ENDPOINT=` still turns tracing off over
    a value in core_api/.env."""
    settings = settings_from(monkeypatch, WEB_ORIGIN="", INTERNAL_SERVICE_KEY="")

    assert settings.web_origin == ""
    assert settings.internal_service_key.get_secret_value() == ""


@pytest.mark.parametrize(
    "value", ['["/keys/old.pem", "/keys/older.pem"]', "/keys/old.pem, /keys/older.pem"]
)
def test_previous_keys_are_a_json_list_or_comma_separated(monkeypatch, value: str) -> None:
    settings = settings_from(monkeypatch, JWT_PREVIOUS_PUBLIC_KEY_PATHS=value)

    assert settings.jwt_previous_public_key_paths == ["/keys/old.pem", "/keys/older.pem"]


def test_a_wrong_value_still_fails(monkeypatch) -> None:
    with pytest.raises(ValueError, match="smtp_port"):
        settings_from(monkeypatch, SMTP_PORT="not-a-port")
