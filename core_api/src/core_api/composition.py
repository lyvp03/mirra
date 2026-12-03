"""Builds adapters and services from the settings, for the app and the worker."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from pathlib import Path

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core_api.adapters.email import (
    EmailSender,
    OutboxEmailSender,
    RedisEmailQueue,
    SmtpEmailSender,
)
from core_api.adapters.login_throttle import RedisLoginThrottle
from core_api.adapters.passwords import Argon2Hasher
from core_api.core.config import Settings
from core_api.core.jobs import RedisIdempotencyStore, RedisStreamPublisher
from core_api.core.security import Rs256Signer, TokenSigner
from core_api.core.storage import MinioStorage
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.catalog import PRODUCTS_BUCKET
from core_api.services.auth import AuthDeps, AuthService
from core_api.services.cart import CartService
from core_api.services.catalog import CatalogService
from core_api.services.faqs import FaqService
from core_api.services.orders import OrderDeps, OrderService
from core_api.services.payments import PaymentService
from core_api.services.pricing import PricingService
from core_api.services.profile import ProfileService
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


def check_service_key(settings: Settings) -> None:
    if settings.env == "prod" and not settings.internal_service_key.get_secret_value():
        raise RuntimeError("INTERNAL_SERVICE_KEY is needed: ai_service calls core with it")


def uow_factory(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> Callable[[], SqlAlchemyUnitOfWork]:
    return lambda: SqlAlchemyUnitOfWork(sessionmaker)


def create_shop_services(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> tuple[CatalogService, SettingsService]:
    factory = uow_factory(sessionmaker)
    provider = DbSettingsProvider(factory)
    catalog = CatalogService(factory, PricingService(factory), create_storage(settings), provider)
    return catalog, SettingsService(provider)


def create_cart_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> CartService:
    factory = uow_factory(sessionmaker)
    return CartService(
        factory, PricingService(factory), create_storage(settings), RedisIdempotencyStore(redis)
    )


def create_order_service(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis
) -> OrderService:
    factory = uow_factory(sessionmaker)
    deps = OrderDeps(
        uow_factory=factory,
        pricing=PricingService(factory),
        storage=create_storage(settings),
        idempotency=RedisIdempotencyStore(redis),
        settings=DbSettingsProvider(factory),
        emails=RedisEmailQueue(RedisStreamPublisher(redis)),
        payments=PaymentService(),  # the payOS gateway arrives with C6
        web_url=settings.public_web_url,
    )
    return OrderService(deps)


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
