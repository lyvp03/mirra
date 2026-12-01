"""CH-01..CH-07: HttpCoreApiClient (B5 2-5, 3, 4-2; BR17) over a mocked transport, no network."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.core.errors import AppError

BASE = "http://core.test"
SERVICE_KEY = "svc-key-123"


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[HttpCoreApiClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = HttpCoreApiClient(BASE, SERVICE_KEY, transport=httpx.MockTransport(record))
    return client, seen


def ok(payload: object) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _: httpx.Response(200, json=payload)


def problem(status: int, code: str, detail: str = "x") -> Callable[[httpx.Request], httpx.Response]:
    body = {"type": "t", "title": "t", "status": status, "code": code, "detail": detail}
    return lambda _: httpx.Response(
        status, json=body, headers={"content-type": "application/problem+json"}
    )


async def test_ch01_public_request_uses_api_prefix_and_user_token() -> None:
    client, seen = make_client(ok({"slug": "dam"}))
    assert isinstance(client, CoreApiClient)

    assert await client.request("GET", "/products/dam?x=1", "user-token") == {"slug": "dam"}
    await client.request("POST", "/cart/items", None, json={"variant_id": "v", "quantity": 1})

    first, second = seen
    assert str(first.url) == f"{BASE}/api/v1/products/dam?x=1"
    assert first.headers["authorization"] == "Bearer user-token"  # BR17: acts as the user
    assert second.method == "POST" and "authorization" not in second.headers  # guest
    assert json.loads(second.content) == {"variant_id": "v", "quantity": 1}


async def test_ch08_public_requests_carry_the_service_key_too() -> None:
    # ADR 0018: core does not count them against the public rate limit; who the request acts
    # for is still the user's token alone.
    client, seen = make_client(ok({}))
    await client.request("GET", "/products", "user-token")
    await client.request("GET", "/products", None)

    signed_in, guest = seen
    assert [r.headers["x-service-key"] for r in seen] == [SERVICE_KEY, SERVICE_KEY]
    assert signed_in.headers["authorization"] == "Bearer user-token"
    assert "authorization" not in guest.headers
    assert all(SERVICE_KEY not in str(r.url) for r in seen)


async def test_ch09_without_a_configured_key_public_requests_send_none() -> None:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = HttpCoreApiClient(BASE, "", transport=httpx.MockTransport(record))
    await client.request("GET", "/products", None)
    assert "x-service-key" not in seen[0].headers


async def test_ch02_internal_request_uses_service_key_and_params() -> None:
    client, seen = make_client(ok({"ids": []}))
    await client.internal("/internal/v1/index-documents/PRODUCT", {"page": 2})
    [request] = seen
    assert request.url.path == "/internal/v1/index-documents/PRODUCT"
    assert request.url.params["page"] == "2"
    assert request.headers["x-service-key"] == SERVICE_KEY
    assert "authorization" not in request.headers
    assert SERVICE_KEY not in str(request.url)


@pytest.mark.parametrize(
    ("status", "core_code", "expected"),
    [
        (404, "NOT_FOUND", "NOT_FOUND"),  # known code kept
        (409, "OUT_OF_STOCK", "OUT_OF_STOCK"),  # the agent explains it (B7 4-6)
        (409, "PRICE_CHANGED", "VALIDATION_ERROR"),  # unknown to ai: mapped by status
        (422, "VALIDATION_ERROR", "VALIDATION_ERROR"),
        (401, "UNAUTHENTICATED", "UNAUTHENTICATED"),
        (403, "FORBIDDEN", "FORBIDDEN"),
        (429, "RATE_LIMITED", "RATE_LIMITED"),
    ],
)
async def test_ch03_core_4xx_becomes_app_error(status, core_code, expected) -> None:
    client, _ = make_client(problem(status, core_code, "chi tiết"))
    with pytest.raises(AppError) as exc:
        await client.request("GET", "/products/x", None)
    assert exc.value.code == expected
    assert core_code in exc.value.detail and "chi tiết" in exc.value.detail


async def test_ch04_core_5xx_is_retryable() -> None:
    client, _ = make_client(lambda _: httpx.Response(503, text="maintenance"))
    with pytest.raises(AppError) as exc:
        await client.internal("/internal/v1/index-documents/FAQ", {})
    assert exc.value.status >= 500  # agent read tools retry once on 5xx (B7 3-5)


async def test_ch05_network_error_is_retryable_and_hides_the_key() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client, _ = make_client(fail)
    with pytest.raises(AppError) as exc:
        await client.request("GET", "/products", None)
    assert exc.value.status >= 500
    assert "core-api" in exc.value.detail
    assert SERVICE_KEY not in str(exc.value)


async def test_ch06_empty_body_and_bad_json() -> None:
    client, _ = make_client(lambda _: httpx.Response(204))
    assert await client.request("DELETE", "/cart/items/v", "t") == {}
    bad, _ = make_client(lambda _: httpx.Response(200, text="<html>"))
    with pytest.raises(AppError) as exc:
        await bad.request("GET", "/products", None)
    assert exc.value.status >= 500


def test_ch07_configuration_is_required() -> None:
    with pytest.raises(ValueError, match="CORE_API_BASE_URL"):
        HttpCoreApiClient("", SERVICE_KEY)
