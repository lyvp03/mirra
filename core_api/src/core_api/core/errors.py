"""Application errors rendered as RFC 9457 problem+json with a B5 `code` (B5 1-4, 7-1; B6 2).

Services raise `AppError(code)` and never `HTTPException`. One set of handlers converts AppError,
request validation errors, Starlette HTTP errors and unhandled exceptions.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"

# code -> (HTTP status, title): every code of B5 7-1 that core raises, plus ADR 0001.
ERROR_CATALOG: dict[str, tuple[int, str]] = {
    # General.
    "VALIDATION_ERROR": (422, "Validation error"),
    "UNAUTHENTICATED": (401, "Unauthenticated"),
    "FORBIDDEN": (403, "Forbidden"),
    "NOT_FOUND": (404, "Not found"),
    "RATE_LIMITED": (429, "Rate limited"),
    "FEATURE_DISABLED": (503, "Feature disabled"),
    "FILE_TOO_LARGE": (413, "File too large"),
    "UNSUPPORTED_FILE_TYPE": (415, "Unsupported file type"),
    # Not in B5, see docs/adr/0001-error-codes-outside-b5.md
    "METHOD_NOT_ALLOWED": (405, "Method not allowed"),
    "INTERNAL_ERROR": (500, "Internal error"),
    # Accounts.
    "EMAIL_TAKEN": (409, "E-mail already used"),
    "WEAK_PASSWORD": (422, "Weak password"),
    "INVALID_CREDENTIALS": (401, "Invalid credentials"),
    "LOGIN_TEMPORARILY_LOCKED": (429, "Login temporarily locked"),
    "ACCOUNT_LOCKED": (403, "Account locked"),
    "TOKEN_INVALID_OR_EXPIRED": (400, "Link invalid or expired"),
    "EMAIL_NOT_VERIFIED": (403, "E-mail not verified"),
    "ADDRESS_LIMIT_REACHED": (409, "Address limit reached"),
    # Products (administration).
    "SLUG_TAKEN": (409, "Slug already used"),
    "SKU_TAKEN": (409, "SKU already used"),
    "FLAT_LAY_REQUIRED": (409, "Try-on reference image required"),
    "NOT_PUBLISHABLE": (409, "Product cannot be published"),
    "PRODUCT_HAS_ORDERS": (409, "Product has orders"),
    "PROMOTION_OVERLAP": (409, "Promotions overlap"),
    "INVALID_QUANTITY": (409, "Invalid quantity"),
    # Orders and payments.
    "PRICE_CHANGED": (409, "Price changed"),
    "OUT_OF_STOCK": (409, "Out of stock"),
    "PRODUCT_UNAVAILABLE": (409, "Product unavailable"),
    "INVALID_WARD": (422, "Invalid ward"),
    "CANNOT_CANCEL": (409, "Order cannot be cancelled"),
    "INVALID_TRANSITION": (409, "Invalid order transition"),
    "PHONE_CHECK_REQUIRED": (409, "Phone check required"),
    "ORDER_TOKEN_EXPIRED": (410, "Order link expired"),
    "REVIEW_NOT_ALLOWED": (409, "Review not allowed"),
    "ALREADY_REVIEWED": (409, "Already reviewed"),
    "PAYMENT_GATEWAY_ERROR": (502, "Payment gateway error"),
    "INVALID_SIGNATURE": (400, "Invalid signature"),
    # Settings.
    "UNKNOWN_SETTING": (404, "Unknown setting"),
    "INVALID_SETTING_VALUE": (422, "Invalid setting value"),
}

# Starlette raises HTTPException for routing problems (404, 405); map statuses back to codes.
# Explicit list: feature codes share statuses (429, 401, 409) and must never take them over.
_GENERIC_CODES = (
    "VALIDATION_ERROR",
    "UNAUTHENTICATED",
    "FORBIDDEN",
    "NOT_FOUND",
    "RATE_LIMITED",
    "FILE_TOO_LARGE",
    "UNSUPPORTED_FILE_TYPE",
    "METHOD_NOT_ALLOWED",
)
_CODE_BY_STATUS = {ERROR_CATALOG[code][0]: code for code in _GENERIC_CODES}

_LOCATIONS = {"body", "query", "path", "header", "cookie"}


@dataclass(frozen=True)
class FieldError:
    field: str
    message: str


class AppError(Exception):
    """Business error carrying a B5 `code`; its HTTP status comes from ERROR_CATALOG."""

    def __init__(
        self,
        code: str,
        detail: str = "",
        errors: Iterable[FieldError] = (),
        headers: dict[str, str] | None = None,
        extensions: dict[str, Any] | None = None,
        status: int | None = None,
    ) -> None:
        if code not in ERROR_CATALOG:
            raise ValueError(f"Unknown error code {code!r}: add it to ERROR_CATALOG (B5 7-1)")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        # The catalogue's status, unless a decision fixes another one for a case (ADR 0026 D7).
        self.status = status or ERROR_CATALOG[code][0]
        self.detail = detail
        self.errors = list(errors)
        self.headers = headers or {}
        self.extensions = extensions or {}  # extra problem members, e.g. reset_at (RFC 9457 3.2)


def problem_response(
    base_url: str,
    code: str,
    detail: str = "",
    errors: Sequence[FieldError] = (),
    headers: dict[str, str] | None = None,
    status: int | None = None,
    extensions: dict[str, Any] | None = None,
) -> JSONResponse:
    default_status, title = ERROR_CATALOG[code]
    status = status or default_status
    body: dict[str, Any] = {
        **(extensions or {}),  # first, so standard members always win
        "type": f"{base_url.rstrip('/')}/{code.lower().replace('_', '-')}",
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        body["detail"] = detail  # for developers only (B5 1-4)
    if errors:
        body["errors"] = [{"field": e.field, "message": e.message} for e in errors]
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def field_path(loc: Sequence[str | int]) -> str:
    """("body", "lines", 0, "quantity") -> "lines[0].quantity" (format of the B5 example)."""
    parts = loc[1:] if loc and loc[0] in _LOCATIONS else loc
    path = ""
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else str(part)
    return path


def install_error_handlers(app: FastAPI, base_url: str) -> None:
    async def on_app_error(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, AppError)
        return problem_response(
            base_url,
            exc.code,
            exc.detail,
            exc.errors,
            exc.headers,
            status=exc.status,
            extensions=exc.extensions,
        )

    async def on_validation_error(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        errors = [FieldError(field_path(e["loc"]), e["msg"]) for e in exc.errors()]
        return problem_response(base_url, "VALIDATION_ERROR", "Request validation failed", errors)

    async def on_http_error(_: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, StarletteHTTPException)
        fallback = "INTERNAL_ERROR" if exc.status_code >= 500 else "VALIDATION_ERROR"
        code = _CODE_BY_STATUS.get(exc.status_code, fallback)
        detail = exc.detail if isinstance(exc.detail, str) else ""
        return problem_response(base_url, code, detail, headers=exc.headers, status=exc.status_code)

    async def on_unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Logged with traceback; the client only gets a generic message.
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return problem_response(base_url, "INTERNAL_ERROR", "Unexpected error")

    app.add_exception_handler(AppError, on_app_error)
    app.add_exception_handler(RequestValidationError, on_validation_error)
    app.add_exception_handler(StarletteHTTPException, on_http_error)
    app.add_exception_handler(Exception, on_unhandled)
