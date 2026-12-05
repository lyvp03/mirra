"""Builds adapters and services from the settings, for the app and the worker."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from pathlib import Path

import httpx
from redis.asyncio import Redis
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core_api.adapters.ai_usage import HttpAiUsageClient
from core_api.adapters.email import (
    EmailSender,
    OutboxEmailSender,
    RedisEmailQueue,
    SmtpEmailSender,
)
from core_api.adapters.login_throttle import RedisLoginThrottle
from core_api.adapters.passwords import Argon2Hasher
from core_api.adapters.payments import (
    FakePaymentGateway,
    PaymentGateway,
    PaymentLinkCache,
    PayOSGateway,
)
from core_api.core.config import Settings
from core_api.core.jobs import (
    EventPublisher,
    RedisIdempotencyStore,
    RedisPubSubNotifier,
    RedisStreamPublisher,
)
from core_api.core.security import Rs256Signer, TokenSigner
from core_api.core.storage import MinioStorage, ObjectStorage
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.catalog import PRODUCTS_BUCKET
from core_api.services.account_admin import AccountAdminService
from core_api.services.auth import AuthDeps, AuthService
from core_api.services.cart import CartService
from core_api.services.catalog import CatalogService
from core_api.services.catalog_admin import AdminProductView
from core_api.services.faqs import FaqService
from core_api.services.inventory import InventoryService
from core_api.services.orders import OrderDeps, OrderService
from core_api.services.payments import PaymentService
from core_api.services.pricing import PricingService
from core_api.services.profile import ProfileService
from core_api.services.reports import ReportService
from core_api.services.settings import DbSettingsProvider, SettingsService

logger = logging.getLogger(__name__)

SERVICE_DIR = Path(__file__).resolve().parents[2]  # core_api/, also inside the image


def _path(value: str) -> Path:
    """Relative paths are relative to core_api/."""
    path = Path(value)
    return path if path.is_absolute() else SERVICE_DIR / path


def create_signer(settings: Settings) -> TokenSigner | None:
    """None (accounts are switched off) when there is no key, except in production, where
    starting without one is a mistake."""
    key = _path(settings.jwt_private_key_path)
    if not key.is_file():
        if settings.env == "prod":
            raise RuntimeError(f"No signing key at {key} (JWT_PRIVATE_KEY_PATH)")
        logger.warning("No signing key at %s; create one with scripts/dev_keys.py", key)
        return None
    previous = [_path(p).read_bytes() for p in settings.jwt_previous_public_key_paths]
    return Rs256Signer(key.read_bytes(), previous)


def create_storage(
    settings: Settings, public_buckets: Iterable[str] = (PRODUCTS_BUCKET,)
) -> MinioStorage:
    return MinioStorage(
        settings.minio_endpoint,
        settings.minio_access_key,
        settings.minio_secret_key.get_secret_value(),
        secure=settings.minio_secure,
        public_endpoint=settings.minio_public_endpoint,
        public_secure=settings.minio_public_secure,
        public_buckets=public_buckets,
    )


def check_public_web_url(settings: Settings) -> None:
    """The default points at a developer's machine; in production the links must be real."""
    if settings.env == "prod" and "public_web_url" not in settings.model_fields_set:
        raise RuntimeError("PUBLIC_WEB_URL is needed: the links in e-mails point there")


# The values docker-compose.yml, .env.example and the Settings defaults use on a developer's
# machine (plan C11 section 2). Production with any of them is a mistake, never a choice.
DEV_DB_PASSWORDS = frozenset({"mirra_core_dev", "postgres_dev", "mirra_backup_dev"})
DEV_SECRETS: dict[str, frozenset[str]] = {
    "MINIO_SECRET_KEY": frozenset({"mirra_minio_dev"}),
    "BACKUP_S3_SECRET_KEY": frozenset({"mirra_minio_dev"}),
    "INTERNAL_SERVICE_KEY": frozenset({"mirra_internal_dev"}),
    "AI_SERVICE_KEY": frozenset({"mirra_ai_internal_dev"}),
}
DEV_KEY_DIR = ".dev-keys"  # scripts/dev_keys.py


def _db_password(url: str) -> str | None:
    if not url:
        return None
    try:
        return make_url(url).password  # type: ignore[return-value]
    except ArgumentError:
        return None


def dev_values_in(settings: Settings) -> list[str]:
    """The names of the variables that still hold a development value."""
    found = [
        name
        for name, url in (
            ("DATABASE_URL", settings.database_url),
            ("BACKUP_DATABASE_URL", settings.backup_database_url),
        )
        if _db_password(url) in DEV_DB_PASSWORDS
    ]
    secrets = {
        "MINIO_SECRET_KEY": settings.minio_secret_key,
        "BACKUP_S3_SECRET_KEY": settings.backup_s3_secret_key,
        "INTERNAL_SERVICE_KEY": settings.internal_service_key,
        "AI_SERVICE_KEY": settings.ai_service_key,
    }
    found += [
        name for name, value in secrets.items() if value.get_secret_value() in DEV_SECRETS[name]
    ]
    if DEV_KEY_DIR in Path(settings.jwt_private_key_path).parts:
        found.append("JWT_PRIVATE_KEY_PATH")
    return found


def check_no_dev_values(settings: Settings) -> None:
    """ENV=prod refuses to start with any known development secret or the development signing
    key (plan C11 section 2). PAYMENT_GATEWAY=fake stays a warning (ADR 0026 D1)."""
    if settings.env != "prod":
        return
    if found := dev_values_in(settings):
        raise RuntimeError(
            "ENV=prod with development values in "
            + ", ".join(found)
            + ": set production secrets (deploy/env/core.env.example) and a key outside .dev-keys"
        )


def check_payment_gateway(settings: Settings) -> None:
    """ADR 0026 D1: production with payOS needs its keys; the fake in production only warns."""
    if settings.env != "prod":
        return
    if settings.payment_gateway == "fake":
        logger.warning("PAYMENT_GATEWAY=fake in production: VietQR payments are not real")
        return
    missing = [
        name
        for name, value in (
            ("PAYOS_CLIENT_ID", settings.payos_client_id),
            ("PAYOS_API_KEY", settings.payos_api_key.get_secret_value()),
            ("PAYOS_CHECKSUM_KEY", settings.payos_checksum_key.get_secret_value()),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(f"PAYMENT_GATEWAY=payos needs {', '.join(missing)}")


def payment_return_url(settings: Settings) -> str:
    """payOS return and cancel URL: S08 of that order (ADR 0026 D5); `{code}` is filled in."""
    return f"{settings.public_web_url.rstrip('/')}/checkout/payment/{{code}}?from=payos"


def create_payment_gateway(settings: Settings, redis: Redis) -> PaymentGateway:
    if settings.payment_gateway == "payos":
        url = payment_return_url(settings)
        return PayOSGateway(
            httpx.AsyncClient(),
            settings.payos_client_id,
            settings.payos_api_key.get_secret_value(),
            settings.payos_checksum_key.get_secret_value(),
            base_url=settings.payos_base_url,
            return_url=url,
            cancel_url=url,
        )
    return FakePaymentGateway(redis, settings.public_web_url)


def check_service_key(settings: Settings) -> None:
    if settings.env == "prod" and not settings.internal_service_key.get_secret_value():
        raise RuntimeError("INTERNAL_SERVICE_KEY is needed: ai_service calls core with it")


def uow_factory(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> Callable[[], SqlAlchemyUnitOfWork]:
    return lambda: SqlAlchemyUnitOfWork(sessionmaker)


def create_shop_services(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> tuple[CatalogService, PricingService, SettingsService]:
    return create_catalog_services(
        uow_factory(sessionmaker), create_storage(settings), RedisStreamPublisher(redis)
    )


def create_catalog_services(
    factory: Callable[[], SqlAlchemyUnitOfWork],
    storage: ObjectStorage,
    events: EventPublisher,
    bucket: str = PRODUCTS_BUCKET,
) -> tuple[CatalogService, PricingService, SettingsService]:
    """Also for tests that record the events or use their own bucket."""
    provider = DbSettingsProvider(factory)
    view = AdminProductView(storage, bucket)
    pricing = PricingService(factory, events=events, view=view)
    catalog = CatalogService(factory, pricing, storage, provider, events, bucket=bucket)
    return catalog, pricing, SettingsService(provider, factory, events)


def create_cart_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> CartService:
    factory = uow_factory(sessionmaker)
    return CartService(
        factory, PricingService(factory), create_storage(settings), RedisIdempotencyStore(redis)
    )


def create_order_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> tuple[OrderService, PaymentService]:
    factory = uow_factory(sessionmaker)
    provider = DbSettingsProvider(factory)
    emails = RedisEmailQueue(RedisStreamPublisher(redis))
    payments = PaymentService(
        create_payment_gateway(settings, redis),
        PaymentLinkCache(redis),
        RedisPubSubNotifier(redis),
        emails,
        provider,
        factory,
        settings.public_web_url,
    )
    deps = OrderDeps(
        uow_factory=factory,
        pricing=PricingService(factory),
        storage=create_storage(settings),
        idempotency=RedisIdempotencyStore(redis),
        settings=provider,
        emails=emails,
        payments=payments,
        web_url=settings.public_web_url,
    )
    return OrderService(deps), payments


def create_inventory_service(sessionmaker: async_sessionmaker[AsyncSession]) -> InventoryService:
    factory = uow_factory(sessionmaker)
    return InventoryService(factory, DbSettingsProvider(factory))


def create_faq_service(sessionmaker: async_sessionmaker[AsyncSession], redis: Redis) -> FaqService:
    return FaqService(uow_factory(sessionmaker), RedisStreamPublisher(redis))


def create_account_services(
    settings: Settings,
    sessionmaker: async_sessionmaker[AsyncSession],
    redis: Redis,
    signer: TokenSigner,
) -> tuple[AuthService, ProfileService]:
    deps = AuthDeps(
        uow_factory=uow_factory(sessionmaker),
        hasher=Argon2Hasher(),
        throttle=RedisLoginThrottle(redis),
        signer=signer,
        emails=RedisEmailQueue(RedisStreamPublisher(redis)),
        web_url=settings.public_web_url,
    )
    return AuthService(deps), ProfileService(deps)


def create_account_admin_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> AccountAdminService:
    return AccountAdminService(
        uow_factory(sessionmaker),
        RedisEmailQueue(RedisStreamPublisher(redis)),
        settings.public_web_url,
    )


def create_report_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> ReportService:
    ai = HttpAiUsageClient(settings.ai_service_url, settings.ai_service_key.get_secret_value())
    return ReportService(uow_factory(sessionmaker), ai)


def create_email_sender(settings: Settings) -> EmailSender:
    if settings.smtp_host:
        return SmtpEmailSender(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_from,
            user=settings.smtp_user,
            password=settings.smtp_password.get_secret_value(),
            starttls=settings.smtp_starttls,
        )
    if settings.env == "prod":
        raise RuntimeError("SMTP_HOST is needed to send e-mail")
    directory = _path(settings.email_outbox_dir)
    logger.warning("No SMTP configured: e-mails are written to %s", directory)
    return OutboxEmailSender(directory)
