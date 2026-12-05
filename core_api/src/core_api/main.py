"""The core-api application (B3 2-2).

Run with: uv run uvicorn core_api.main:create_app --factory --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.telemetry import TelemetryConfig
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter

from core_api.api import (
    addresses,
    admin_accounts,
    admin_inventory,
    admin_orders,
    admin_pricing,
    admin_products,
    admin_reports,
    admin_settings,
    admin_units,
    auth,
    cart,
    catalog,
    dev,
    faqs,
    health,
    internal,
    orders,
    payments,
    reviews,
)
from core_api.api.rate_limit import RateLimitMiddleware
from core_api.composition import (
    check_no_dev_values,
    check_payment_gateway,
    check_public_web_url,
    check_service_key,
    create_account_admin_service,
    create_account_services,
    create_cart_service,
    create_faq_service,
    create_inventory_service,
    create_order_service,
    create_report_service,
    create_shop_services,
    create_signer,
    uow_factory,
)
from core_api.core.config import Settings
from core_api.core.db import create_engine, create_sessionmaker
from core_api.core.errors import install_error_handlers
from core_api.core.logging import configure_logging
from core_api.core.redis import create_redis
from core_api.core.security import TokenSigner
from core_api.core.telemetry import instrument_engine, setup_telemetry, shutdown_telemetry
from core_api.services.admin_units import AdminUnitService
from core_api.services.reviews import ReviewService

API_PREFIX = "/api/v1"  # B5 1-1: the public prefix of core-api


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings)
    instrument_engine(engine)
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    app.state.redis = create_redis(settings)
    app.state.admin_unit_service = AdminUnitService(uow_factory(app.state.sessionmaker))
    (
        app.state.catalog_service,
        app.state.pricing_service,
        app.state.settings_service,
    ) = create_shop_services(settings, app.state.sessionmaker, app.state.redis)
    app.state.faq_service = create_faq_service(app.state.sessionmaker, app.state.redis)
    app.state.cart_service = create_cart_service(settings, app.state.sessionmaker, app.state.redis)
    app.state.order_service, app.state.payment_service = create_order_service(
        settings, app.state.sessionmaker, app.state.redis
    )
    app.state.inventory_service = create_inventory_service(app.state.sessionmaker)
    app.state.review_service = ReviewService(uow_factory(app.state.sessionmaker))
    app.state.report_service = create_report_service(settings, app.state.sessionmaker)
    app.state.account_admin_service = create_account_admin_service(
        settings, app.state.sessionmaker, app.state.redis
    )
    if app.state.signer is not None:
        app.state.auth_service, app.state.profile_service = create_account_services(
            settings, app.state.sessionmaker, app.state.redis, app.state.signer
        )
    try:
        yield
    finally:
        await app.state.redis.aclose()
        await engine.dispose()
        shutdown_telemetry()  # sends buffered spans


def _telemetry_config(provider: TracerProvider | None) -> TelemetryConfig:
    """FastAPI's request spans, into our provider only (core.telemetry)."""
    if provider is None:
        return {"tracing": False, "metrics": False, "logs": False}
    return {
        "tracer_provider": provider,
        "metrics": False,
        "logs": False,
        "operation_spans": False,
        "exclude": lambda scope: scope.get("path") == "/health",
    }


def create_app(
    settings: Settings | None = None,
    *,
    span_exporter: SpanExporter | None = None,
    signer: TokenSigner | None = None,
) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    is_dev = settings.env == "dev"

    tracing = setup_telemetry(settings, "core-api", span_exporter)
    app = FastAPI(
        title="Mirra core-api",
        telemetry=_telemetry_config(tracing),
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if is_dev else None,
        openapi_url=f"{API_PREFIX}/openapi.json" if is_dev else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.signer = signer or create_signer(settings)
    check_public_web_url(settings)
    check_service_key(settings)
    check_payment_gateway(settings)
    check_no_dev_values(settings)
    install_error_handlers(app, settings.error_type_base_url)
    if settings.rate_limit_per_minute:
        app.add_middleware(
            RateLimitMiddleware,
            prefix=API_PREFIX,
            per_minute=settings.rate_limit_per_minute,
            error_type_base_url=settings.error_type_base_url,
            service_key=settings.internal_service_key.get_secret_value(),
        )
    if is_dev:
        # Added last, so it wraps the limiter: the browser can read a 429 too.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.web_origin],
            allow_credentials=True,  # the refresh cookie (B5 2-1)
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["Retry-After"],
        )
    app.include_router(health.router)
    app.include_router(auth.router, prefix=API_PREFIX)
    app.include_router(auth.public, prefix=API_PREFIX)
    app.include_router(addresses.router, prefix=API_PREFIX)
    app.include_router(admin_units.router, prefix=API_PREFIX)
    app.include_router(catalog.router, prefix=API_PREFIX)
    app.include_router(reviews.router, prefix=API_PREFIX)
    app.include_router(cart.router, prefix=API_PREFIX)
    app.include_router(orders.checkout, prefix=API_PREFIX)
    app.include_router(orders.router, prefix=API_PREFIX)
    app.include_router(payments.router, prefix=API_PREFIX)
    app.include_router(admin_orders.staff, prefix=API_PREFIX)
    app.include_router(admin_orders.admin, prefix=API_PREFIX)
    app.include_router(admin_inventory.router, prefix=API_PREFIX)
    app.include_router(admin_products.router, prefix=API_PREFIX)
    app.include_router(admin_pricing.router, prefix=API_PREFIX)
    app.include_router(admin_accounts.router, prefix=API_PREFIX)
    app.include_router(admin_settings.router, prefix=API_PREFIX)
    app.include_router(admin_reports.router, prefix=API_PREFIX)
    if is_dev and settings.payment_gateway == "fake":
        app.include_router(dev.router, prefix=API_PREFIX)  # ADR 0026 D1
    app.include_router(faqs.public, prefix=API_PREFIX)
    app.include_router(faqs.admin, prefix=API_PREFIX)
    app.include_router(internal.router)
    return app
