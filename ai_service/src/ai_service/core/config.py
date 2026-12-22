"""Service settings from environment variables (and an optional .env file).

Variable names are not fixed by the design docs; see docs/plans/skeleton.md section 8.5.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    # Safe default: dev-only routes (me-check, OpenAPI docs) stay off unless ENV=dev.
    env: Literal["dev", "test", "prod"] = "prod"
    log_level: str = "INFO"

    # 127.0.0.1, not localhost: on Windows localhost tries ::1 first (compose publishes IPv4 only),
    # which costs ~2 s per new connection and trips the health-check timeout.
    database_url: str = "postgresql+asyncpg://mirra_ai:mirra_ai_dev@127.0.0.1:5432/mirra"
    redis_url: str = "redis://127.0.0.1:6379/0"
    health_timeout_seconds: float = 2.0

    # JWT issued by core-api (B5 2-1, 2-2). JWKS_URL accepts file:// (dev) and http(s)://.
    jwks_url: str = ""
    jwks_cache_ttl_seconds: float = 600  # B5: cache 10 minutes
    jwks_min_refresh_seconds: float = 30  # throttle for forced reloads on unknown kid
    jwks_timeout_seconds: float = 3.0
    jwt_issuer: str = "mirra-core"
    jwt_audience: str = "mirra-ai"

    # problem+json `type` = {ERROR_TYPE_BASE_URL}/{code-in-kebab-case} (B5 1-4)
    error_type_base_url: str = "https://mirra.example/errors"

    # core-api (BR17, B5 2-5). Empty base URL = chat disabled until core-api exists.
    core_api_base_url: str = ""
    core_service_key: SecretStr = SecretStr("")  # ai_service calls core with it
    # Core calls /internal/v1 here with this one (B5 2-5: one key per direction).
    internal_service_key: SecretStr = SecretStr("")
    # The web in development (B5 1-1); production serves everything from one domain.
    web_origin: str = "http://localhost:3000"
    # General limit per client IP on /ai/v1 (B5 1-5); 0 turns it off.
    rate_limit_per_minute: int = Field(default=120, ge=0)
    # OpenTelemetry (B5 6-4), standard variable names. No endpoint = no tracing.
    otel_exporter_otlp_endpoint: str = ""  # OTLP gRPC, e.g. http://jaeger:4317
    otel_service_name: str = ""
    core_api_timeout_seconds: float = 5.0

    # Semantic search (docs/plans/knowledge.md D1, ADR 0005). Must equal the vector column size.
    embedding_dimensions: int = 1024
    embedding_model: str = "gemini-embedding-001"
    gemini_api_key: SecretStr = SecretStr("")

    # Assistant (B5 7-2 settings keys; env for now, core's settings table later).
    chat_guest_session_limit: int = 20
    chat_customer_daily_limit: int = 50
    chat_staff_daily_limit: int = 200  # also Admin (assistant plan D4)
    chat_action_ttl_minutes: int = 10
    chat_conversation_idle_days: int = 7
    chat_guest_session_ttl_seconds: int = 86_400  # B5 2-3: 24 h
    chat_guest_sessions_per_ip_hour: int = 10  # assistant plan D3 (value not in design)
    # ADR 0021 item 4: the signed-in chat is for Customers until Staff and Admin tools reach the
    # real core (roadmap C7). The fake core serves them, so tests and the dev app turn it on.
    chat_staff_enabled: bool = False
    # Chat LLM (ADR 0006). Model names are per provider, so switching LLM_PROVIDER never sends
    # one provider's model name to the other.
    llm_provider: Literal["openai", "gemini"] = "openai"
    llm_timeout_seconds: float = 30.0
    openai_api_key: SecretStr = SecretStr("")
    # Chosen by docs/eval/2026-11-28-chat-llm-comparison.md: same cost per turn as gpt-5-nano
    # (shorter answers), fewer mistakes. The guardrail ran on gpt-5-nano until OpenAI retired
    # it (ADR 0006, amendment 2026-12-18).
    openai_chat_model: str = "gpt-6-luna"
    openai_guardrail_model: str = "gpt-6-luna"
    openai_reasoning_effort: Literal["none", "low", "medium", "high"] = "low"
    # gpt-6-luna refuses "minimal" (400), which would skip the classifier on every message.
    openai_guardrail_reasoning_effort: Literal["none", "low", "medium", "high"] = "none"
    # ADR 0008: the scope check runs on the guardrail model with its own (3 s) budget.
    openai_scope_reasoning_effort: Literal["none", "low", "medium", "high"] = "low"
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    gemini_guardrail_model: str = "gemini-3.5-flash-lite"

    # Tracing to Langfuse Cloud (B3 4-3, B5 6-4; env names = Langfuse SDK names, plan D9).
    # Empty keys = no tracing (NullTraceStore).
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_base_url: str = "https://cloud.langfuse.com"  # EU; US: https://us.cloud.langfuse.com

    # Cost records (NFR13). Prices per `<provider>:<model>`: USD per million [input, output]
    # tokens, or per unit (image, second). No price -> the cost is left empty (ADR 0010).
    # Defaults: docs/eval/2026-11-28-chat-llm-comparison.md (standard tier); embeddings from
    # https://ai.google.dev/gemini-api/docs/pricing (paid tier, read 2026-11-29).
    ai_token_prices: dict[str, tuple[Decimal, Decimal]] = {
        "openai:gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
        "openai:gpt-5-nano": (Decimal("0.05"), Decimal("0.40")),
        "gemini:gemini-embedding-001": (Decimal("0.15"), Decimal("0")),
    }
    # Per image (FASHN: 1 credit, also a 5 s 480p video) and per second (Decart, 720p);
    # help.fashn.ai/plans-and-pricing/api-pricing and docs.platform.decart.ai/getting-started/
    # pricing, read 2026-12-03 (docs/plans/track-p-providers.md).
    ai_unit_prices: dict[str, Decimal] = {
        "fashn:tryon-v1.6": Decimal("0.075"),
        # OpenAI image edit at medium quality, two input pictures: 0.025-0.029 measured in the
        # trial of 2026-12-22 (ADR 0041); rounded up.
        "openai:gpt-image-2.5-sunburst": Decimal("0.03"),
        "decart:lucy-vton-3.6": Decimal("0.02"),
        # iKawn base rate per connected second, platform.ikawn.com usage-billing (2026-12-09).
        "ikawn:mirror-1": Decimal("0.008"),
        "ikawn:mirror-pro-1": Decimal("0.016"),
        # Self-hosted WearAct on a Modal H100 (ADR 0040): GPU, 4 CPU and 32 GB per second of
        # session, modal.com/pricing (2026-12-19). Cold starts and idle minutes are not counted.
        "selfhost:wearact-h100": Decimal("0.0012"),
    }

    # Sensitive photos (UC12.2, ADR 0014): OpenAI moderation with OPENAI_API_KEY. With
    # "openai" and no key, photo uploads are refused; "off" accepts every photo.
    photo_moderation: Literal["openai", "off"] = "openai"
    openai_moderation_model: str = "omni-moderation-latest"

    minio_endpoint: str = "127.0.0.1:9000"
    minio_access_key: str = ""
    minio_secret_key: SecretStr = SecretStr("")
    minio_secure: bool = False
    minio_public_endpoint: str = ""  # the host browsers use, when it differs
    minio_public_secure: bool | None = None  # https for browser URLs; empty: as MINIO_SECURE
    minio_tryon_bucket: str = "tryon"  # private (B3 5-2)
    # Where the try-on provider calls back, and how often a provider without webhooks is
    # polled (stale jobs are checked at the same pace).
    public_base_url: str = "http://127.0.0.1:8001"
    tryon_poll_seconds: int = 15

    # Photo and video try-on (UC12, UC13, UC32): FASHN (ADR 0023) or OpenAI's image edit (ADR
    # 0041, photos only, OPENAI_API_KEY). "" = no provider, the routes answer FEATURE_DISABLED.
    # FASHN does not sign webhooks: the secret goes into the callback URL and is required when
    # the provider is on.
    tryon_provider: Literal["", "fashn", "openai"] = ""
    openai_tryon_model: str = "gpt-image-2.5-sunburst"
    openai_tryon_quality: Literal["low", "medium", "high"] = "medium"
    fashn_api_key: SecretStr = SecretStr("")
    fashn_base_url: str = "https://api.fashn.ai/v1"
    fashn_webhook_secret: SecretStr = SecretStr("")
    fashn_mode: Literal["performance", "balanced", "quality"] = "balanced"

    # Webcam try-on (UC33): Decart `lucy-vton-3.6` (ADR 0023). The base URL and the token path
    # are configurable because the REST path behind the SDK's `tokens.create` is unconfirmed.
    realtime_provider: Literal["", "decart", "ikawn", "selfhost"] = ""
    decart_api_key: SecretStr = SecretStr("")
    decart_base_url: str = "https://api.decart.ai"
    decart_tokens_path: str = "/v1/client/tokens"
    decart_token_seconds: int = Field(default=120, ge=1, le=3600)  # Decart's `expiresIn` range
    # ... or iKawn Mirror (ADR 0033): no cap at creation, the server ends the session.
    ikawn_api_key: SecretStr = SecretStr("")
    ikawn_base_url: str = "https://api.ikawn.com/v1"
    ikawn_model: Literal["mirror-1", "mirror-pro-1"] = "mirror-1"
    # ... or Mirra's own WearAct service `tryon_gpu` on Modal (ADR 0040). The key is the one in
    # Modal Secret `mirra-wearact` (TRYON_GPU_SERVICE_KEY); the browser never sees it.
    selfhost_tryon_url: str = ""
    selfhost_tryon_key: SecretStr = SecretStr("")
    # frames the browser sends: 30 with tryon_gpu's TAEHV decoder, 20 with Wan's
    selfhost_tryon_fps: int = Field(default=30, ge=1, le=30)
    # MediaPipe pose model: python scripts/fetch_models.py
    person_model_path: str = ".models/pose_landmarker_lite.task"

    @field_validator("minio_public_secure", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        """`MINIO_PUBLIC_SECURE=` (as in .env.example) means "as MINIO_SECURE"."""
        return None if value == "" else value


# The development values of docker-compose.yml and .env.example (plan C11 section 2).
DEV_DATABASE_PASSWORDS = frozenset({"mirra_ai_dev"})
DEV_MINIO_SECRET_KEYS = frozenset({"mirra_minio_dev"})
DEV_CORE_SERVICE_KEYS = frozenset({"mirra_internal_dev"})
DEV_INTERNAL_SERVICE_KEYS = frozenset({"mirra_ai_internal_dev"})


def dev_values_in(settings: Settings) -> list[str]:
    """The variables that still hold a known development value. A file:// JWKS is the dev key
    of scripts/dev_keys.py: production reads core's JWKS over HTTP."""
    found = []
    if urlsplit(settings.database_url).password in DEV_DATABASE_PASSWORDS:
        found.append("DATABASE_URL")
    if settings.minio_secret_key.get_secret_value() in DEV_MINIO_SECRET_KEYS:
        found.append("MINIO_SECRET_KEY")
    if settings.core_service_key.get_secret_value() in DEV_CORE_SERVICE_KEYS:
        found.append("CORE_SERVICE_KEY")
    if settings.internal_service_key.get_secret_value() in DEV_INTERNAL_SERVICE_KEYS:
        found.append("INTERNAL_SERVICE_KEY")
    if settings.jwks_url.lower().startswith("file:"):
        found.append("JWKS_URL")
    return found


def ensure_production_ready(settings: Settings) -> None:
    """With ENV=prod the service refuses to start on a development secret."""
    if settings.env != "prod":
        return
    if found := dev_values_in(settings):
        raise RuntimeError(
            "ENV=prod with development values in " + ", ".join(found) + ": set real secrets "
            "(and JWKS_URL to core's https JWKS) before starting in production"
        )
