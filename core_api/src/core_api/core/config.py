"""Settings from environment variables and `core_api/.env`.

Only that file is read: the repository's root `.env` holds the AI service's `DATABASE_URL`.
Secrets are `SecretStr`, so they never print.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Fields an empty variable may set to "": text. For every other field (bool, int, float, choice,
# list) an empty `NAME=` (as env examples and compose pass them) means "not set".
_TEXT = (str, SecretStr)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Safe default: CORS and the OpenAPI documents stay off unless ENV=dev.
    env: Literal["dev", "test", "prod"] = "prod"
    log_level: str = "INFO"

    # 127.0.0.1, not localhost: on Windows localhost tries ::1 first (compose publishes IPv4 only),
    # which costs ~2 s per new connection and trips the health-check timeout.
    database_url: str = "postgresql+asyncpg://mirra_core:mirra_core_dev@127.0.0.1:5432/mirra"
    redis_url: str = "redis://127.0.0.1:6379/0"
    health_timeout_seconds: float = 2.0

    error_type_base_url: str = "https://mirra.example/errors"
    # The web in development (B5 1-1); production serves everything from one domain.
    web_origin: str = "http://localhost:3000"
    # Object storage (B3 5-2). Product photos live in the public bucket `products`.
    minio_endpoint: str = "127.0.0.1:9000"
    minio_public_endpoint: str = ""  # what browsers use, when it differs from the endpoint
    minio_access_key: str = "mirra_minio"
    minio_secret_key: SecretStr = SecretStr("mirra_minio_dev")
    minio_secure: bool = False
    minio_public_secure: bool | None = None  # empty: as MINIO_SECURE

    # What ai_service shows on /internal/v1 (B5 2-5); empty closes those routes.
    internal_service_key: SecretStr = SecretStr("")
    # ai_service for the report's AI numbers (B5 4-3; plan C9 D19): its base URL, without
    # /internal/v1, and the key core shows it (ai_service's INTERNAL_SERVICE_KEY). One key per
    # direction. Empty URL: the report has no AI part.
    ai_service_url: str = ""
    ai_service_key: SecretStr = SecretStr("")

    # Access tokens (B5 2-1). Relative paths are relative to core_api/. Create dev keys
    # with scripts/dev_keys.py. After replacing the key, list the old public key as
    # previous until its tokens have expired.
    jwt_private_key_path: str = "../.dev-keys/private.pem"
    # A JSON list or comma-separated paths.
    jwt_previous_public_key_paths: Annotated[list[str], NoDecode] = []
    # Where links in e-mails point.
    public_web_url: str = "http://localhost:3000"
    # Per client IP on sign-in, registration and password mails (B5 1-5); 0 = off.
    auth_rate_limit_per_minute: int = Field(default=20, ge=0)

    # payOS (B3 5-4; ADR 0026 D1). `fake` runs a deterministic gateway for development, tests
    # and the demo; `payos` needs the three keys, and refuses to start without them in prod.
    payment_gateway: Literal["fake", "payos"] = "fake"
    payos_client_id: str = ""
    payos_api_key: SecretStr = SecretStr("")
    payos_checksum_key: SecretStr = SecretStr("")
    payos_base_url: str = "https://api-merchant.payos.vn"
    # The expiry job of core-worker (UC29); off for the contract run (ADR 0026 D10).
    order_expiry_enabled: bool = True

    # E-mail (core-worker). No SMTP host in dev: mails are written to the outbox folder.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = "Mirra <no-reply@mirra.example>"
    smtp_starttls: bool = True
    email_outbox_dir: str = ".outbox"

    # The first Admin: `python -m core_api.workers create-admin` (B4 8-3).
    admin_email: str = ""
    admin_password: SecretStr = SecretStr("")
    admin_full_name: str = "Quản trị Mirra"

    # General limit per client IP on /api/v1 (B5 1-5); 0 turns it off.
    rate_limit_per_minute: int = Field(default=300, ge=0)

    # Nightly backup of core-worker (B3 5-6, B6 3-5): `pg_dump -n core -n ai` as the read-only
    # role `mirra_backup`, and the bucket `products`, to an S3-compatible store off the VPS.
    # Without an endpoint nothing is scheduled; `core-worker backup` then refuses to run.
    backup_database_url: str = ""  # postgresql://mirra_backup:...@postgres:5432/mirra
    backup_s3_endpoint: str = ""  # host[:port], e.g. <account>.r2.cloudflarestorage.com
    backup_s3_bucket: str = "mirra-backup"
    backup_s3_access_key: str = ""
    backup_s3_secret_key: SecretStr = SecretStr("")
    backup_s3_secure: bool = True
    backup_s3_region: str = ""  # empty: asked from the store (R2 answers "auto")
    backup_keep: int = Field(default=7, ge=1)  # dated sets kept of each kind

    # OpenTelemetry (B5 6-4), standard variable names. No endpoint = no tracing.
    otel_exporter_otlp_endpoint: str = ""  # OTLP gRPC, e.g. http://jaeger:4317
    otel_service_name: str = ""

    @model_validator(mode="before")
    @classmethod
    def _empty_is_unset(cls, data: Any) -> Any:
        """`MINIO_PUBLIC_SECURE=` means "as MINIO_SECURE", `SMTP_PORT=` means 587: an empty
        value of a field that is not text takes the default instead of failing to parse."""
        if not isinstance(data, dict):
            return data
        return {
            key: value
            for key, value in data.items()
            if not (value == "" and key in cls.model_fields and not cls._is_text(key))
        }

    @classmethod
    def _is_text(cls, name: str) -> bool:
        return cls.model_fields[name].annotation in _TEXT

    @field_validator("jwt_previous_public_key_paths", mode="before")
    @classmethod
    def _paths(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [part.strip() for part in text.split(",") if part.strip()]
        return value
