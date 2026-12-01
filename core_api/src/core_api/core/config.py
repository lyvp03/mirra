"""Settings from environment variables and `core_api/.env`.

Only that file is read: the repository's root `.env` holds the AI service's `DATABASE_URL`.
Secrets are `SecretStr`, so they never print.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    # General limit per client IP on /api/v1 (B5 1-5); 0 turns it off.
    rate_limit_per_minute: int = Field(default=300, ge=0)

    # OpenTelemetry (B5 6-4), standard variable names. No endpoint = no tracing.
    otel_exporter_otlp_endpoint: str = ""  # OTLP gRPC, e.g. http://jaeger:4317
    otel_service_name: str = ""
