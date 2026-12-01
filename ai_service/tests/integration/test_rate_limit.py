"""RL-01..RL-03: the general per-IP limit on public endpoints (B5 1-5)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from redis.asyncio import Redis
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from ai_service.api.rate_limit import RateLimitMiddleware
from ai_service.main import create_app
from tests.conftest import build_settings

pytestmark = pytest.mark.integration


class Clock:
    now = 6000.0  # a window start

    def __call__(self) -> float:
        return self.now


@pytest.fixture
async def clean(redis: Redis) -> Redis:
    async for key in redis.scan_iter("ai:rate:*"):
        await redis.delete(key)
    return redis


def limited(redis, clock: Clock) -> Starlette:
    async def ok(_):
        return PlainTextResponse("ok")

    app = Starlette(
        routes=[Route("/ai/v1/x", ok, methods=["GET", "OPTIONS"]), Route("/health", ok)]
    )
    app.add_middleware(
        RateLimitMiddleware,
        prefix="/ai/v1",
        per_minute=2,
        error_type_base_url="https://mirra.example/errors",
        clock=clock,
    )
    app.state.redis = redis
    return app


@pytest.fixture
async def clients(
    clean: Redis,
) -> AsyncIterator[tuple[Clock, httpx.AsyncClient, httpx.AsyncClient]]:
    clock = Clock()
    app = limited(clean, clock)
    first = httpx.ASGITransport(app=app, client=("10.0.0.1", 1))
    second = httpx.ASGITransport(app=app, client=("10.0.0.2", 1))
    async with (
        httpx.AsyncClient(transport=first, base_url="http://test") as one,
        httpx.AsyncClient(transport=second, base_url="http://test") as two,
    ):
        yield clock, one, two


async def test_rl01_limit_per_client_and_window(clients) -> None:
    clock, one, two = clients
    assert [(await one.get("/ai/v1/x")).status_code for _ in range(2)] == [200, 200]
    clock.now += 45

    refused = await one.get("/ai/v1/x")

    assert (refused.status_code, refused.json()["code"]) == (429, "RATE_LIMITED")
    assert refused.headers["retry-after"] == "15"
    assert refused.headers["content-type"] == "application/problem+json"
    assert (await two.get("/ai/v1/x")).status_code == 200  # another address
    clock.now += 15
    assert (await one.get("/ai/v1/x")).status_code == 200  # a new minute


async def test_rl02_health_and_preflight_are_not_counted(clients) -> None:
    _, one, _ = clients
    for _ in range(5):
        assert (await one.get("/health")).status_code == 200
        assert (await one.options("/ai/v1/x")).status_code == 200
    assert (await one.get("/ai/v1/x")).status_code == 200


async def test_rl03_requests_pass_when_redis_is_down(caplog) -> None:
    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2, retry=None)
    app = limited(down, Clock())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        responses = [await client.get("/ai/v1/x") for _ in range(4)]
    await down.aclose()
    assert [r.status_code for r in responses] == [200] * 4
    assert "Rate limit unavailable" in caplog.text


async def test_rl03_the_app_installs_it_when_configured() -> None:
    on = create_app(build_settings(rate_limit_per_minute=5))
    off = create_app(build_settings())
    names = [[m.cls.__name__ for m in app.user_middleware] for app in (on, off)]
    # Outermost first: CORS (dev) wraps the limiter, so the browser can read a 429.
    assert names == [["CORSMiddleware", "RateLimitMiddleware"], ["CORSMiddleware"]]
