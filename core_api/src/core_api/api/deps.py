"""Dependencies shared by routes: the signed-in user, the services, the sign-in rate limit."""

from __future__ import annotations

import logging
import time
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError

from core_api.core.errors import AppError
from core_api.core.security import CurrentUser, TokenSigner
from core_api.core.service_key import HEADER, is_service_key
from core_api.domain.roles import Role
from core_api.services.account_admin import AccountAdminService
from core_api.services.admin_units import AdminUnitService
from core_api.services.auth import AuthService
from core_api.services.cart import CartService
from core_api.services.catalog import CatalogService
from core_api.services.faqs import FaqService
from core_api.services.inventory import InventoryService
from core_api.services.orders import OrderService
from core_api.services.payments import PaymentService
from core_api.services.pricing import PricingService
from core_api.services.profile import ProfileService
from core_api.services.reports import ReportService
from core_api.services.reviews import ReviewService
from core_api.services.settings import SettingsService

logger = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)
_WINDOW_SECONDS = 60
_clock = time.time  # replaced in tests


def get_signer(request: Request) -> TokenSigner:
    signer = request.app.state.signer
    if signer is None:
        raise AppError("FEATURE_DISABLED", "No signing key is configured (JWT_PRIVATE_KEY_PATH)")
    return signer


def get_auth_service(request: Request) -> AuthService:
    get_signer(request)  # without a key there are no sessions
    return request.app.state.auth_service


def get_profile_service(request: Request) -> ProfileService:
    get_signer(request)  # without a key there are no sessions
    return request.app.state.profile_service


def get_admin_unit_service(request: Request) -> AdminUnitService:
    return request.app.state.admin_unit_service


def get_cart_service(request: Request) -> CartService:
    return request.app.state.cart_service


def get_catalog_service(request: Request) -> CatalogService:
    return request.app.state.catalog_service


def get_pricing_service(request: Request) -> PricingService:
    return request.app.state.pricing_service


def get_faq_service(request: Request) -> FaqService:
    return request.app.state.faq_service


def get_settings_service(request: Request) -> SettingsService:
    return request.app.state.settings_service


def get_account_admin_service(request: Request) -> AccountAdminService:
    return request.app.state.account_admin_service


def get_report_service(request: Request) -> ReportService:
    return request.app.state.report_service


def get_review_service(request: Request) -> ReviewService:
    return request.app.state.review_service


def get_order_service(request: Request) -> OrderService:
    return request.app.state.order_service


def get_payment_service(request: Request) -> PaymentService:
    return request.app.state.payment_service


def get_inventory_service(request: Request) -> InventoryService:
    return request.app.state.inventory_service


async def get_current_user(
    signer: Annotated[TokenSigner, Depends(get_signer)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    if credentials is None:
        raise AppError(
            "UNAUTHENTICATED", "Missing bearer token", headers={"WWW-Authenticate": "Bearer"}
        )
    return signer.verify_access(credentials.credentials)


async def get_optional_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser | None:
    """Public routes a Customer may also use signed in (B5 2-3): None without a token, else
    the token must be ours and valid."""
    if credentials is None:
        return None
    return get_signer(request).verify_access(credentials.credentials)


UserDep = Annotated[CurrentUser, Depends(get_current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]
AuthDep = Annotated[AuthService, Depends(get_auth_service)]


def require_role(*roles: Role):
    async def check(user: UserDep) -> CurrentUser:
        if user.role not in roles:
            raise AppError("FORBIDDEN", "Not allowed for this role")
        return user

    return check


def require_service_key(request: Request) -> None:
    expected = request.app.state.settings.internal_service_key.get_secret_value()
    if not is_service_key(request.headers.get(HEADER), expected):
        raise AppError("UNAUTHENTICATED", "The service key is missing or wrong")


def client_ip(request: Request) -> str:
    # Behind the reverse proxy, uvicorn puts the real address here (--proxy-headers).
    return request.client.host if request.client else "unknown"


async def limit_sign_in(request: Request) -> None:
    """Stricter per-IP limit on the endpoints that guess or send mail (B5 1-5)."""
    limit = request.app.state.settings.auth_rate_limit_per_minute
    if not limit:
        return
    now = _clock()
    key = f"core:rate:auth:{client_ip(request)}:{int(now // _WINDOW_SECONDS)}"
    try:
        async with request.app.state.redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, _WINDOW_SECONDS)
            count, _ = await pipeline.execute()
    except (RedisError, OSError):
        # The sign-in throttle also needs Redis, so passwords cannot be guessed meanwhile.
        logger.warning("Sign-in rate limit unavailable, request allowed", exc_info=True)
        return
    if count > limit:
        retry_after = _WINDOW_SECONDS - int(now % _WINDOW_SECONDS)
        raise AppError(
            "RATE_LIMITED", "Too many requests", headers={"Retry-After": str(retry_after)}
        )
