"""CF-07 (with Redis and Postgres): the general rate limit and traces across the pieces."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind
from sqlalchemy import text
from tests.conftest import build_settings

from core_api.api.rate_limit import RateLimitMiddleware
from core_api.core import telemetry
from core_api.core.db import create_engine
from core_api.core.jobs import RedisStreamPublisher
from core_api.core.streams import StreamConsumer
from core_api.main import create_app

pytestmark = pytest.mark.integration

TRACE_ID = "0af7651916cd43dd8448eb211c80319c"
INCOMING = f"00-{TRACE_ID}-b7ad6b7169203331-01"
WEB = "http://localhost:3000"


async def test_cf07_requests_over_the_limit_are_refused_readably(redis) -> None:
    async for key in redis.scan_iter("core:rate:*"):
        await redis.delete(key)
    app = create_app(build_settings(rate_limit_per_minute=2))
    app.state.redis = redis
    for installed in app.user_middleware:
        if installed.cls is RateLimitMiddleware:
            installed.kwargs["clock"] = lambda: 6000.0  # all requests in one minute
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        allowed = [await client.get("/api/v1/none", headers={"Origin": WEB}) for _ in range(2)]
        refused = await client.get("/api/v1/none", headers={"Origin": WEB})

    assert [r.status_code for r in allowed] == [404, 404]
    assert (refused.status_code, refused.json()["code"]) == (429, "RATE_LIMITED")
    assert 0 < int(refused.headers["retry-after"]) <= 60
    assert refused.headers["access-control-allow-origin"] == WEB


async def test_aoc09_the_ai_service_is_not_counted(redis) -> None:
    async for key in redis.scan_iter("core:rate:*"):
        await redis.delete(key)
    app = create_app(build_settings(rate_limit_per_minute=1, internal_service_key="s3cret"))
    app.state.redis = redis
    for installed in app.user_middleware:
        if installed.cls is RateLimitMiddleware:
            installed.kwargs["clock"] = lambda: 12000.0
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        service = [
            await client.get("/api/v1/none", headers={"X-Service-Key": "s3cret"}) for _ in range(5)
        ]
        wrong = [
            await client.get("/api/v1/none", headers={"X-Service-Key": "guess"}) for _ in range(2)
        ]

    assert [r.status_code for r in service] == [404] * 5
    assert [r.status_code for r in wrong] == [404, 429]


@pytest.fixture
def exporter() -> Iterator[InMemorySpanExporter]:
    yield InMemorySpanExporter()
    telemetry.shutdown_telemetry()


def spans(exporter: InMemorySpanExporter) -> list:
    assert telemetry._provider is not None
    telemetry._provider.force_flush()
    return list(exporter.get_finished_spans())


async def test_cf07_a_request_continues_its_trace_into_calls(exporter) -> None:
    app = create_app(build_settings(), span_exporter=exporter)
    forwarded: list[str] = []

    @app.get("/api/v1/probe")
    async def probe() -> dict[str, str]:
        async with httpx.AsyncClient() as client:
            try:
                await client.get("http://127.0.0.1:9/ai")
            except httpx.ConnectError as exc:
                forwarded.append(exc.request.headers["traceparent"])
        return {}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.get("/api/v1/probe", headers={"traceparent": INCOMING})

    assert forwarded and forwarded[0].split("-")[1] == TRACE_ID
    kinds = {s.kind for s in spans(exporter) if f"{s.context.trace_id:032x}" == TRACE_ID}
    assert {SpanKind.SERVER, SpanKind.CLIENT} <= kinds


class Recorder(StreamConsumer):
    group = "test-telemetry"

    def __init__(self, redis, stream: str) -> None:
        super().__init__(redis, "c1", block_ms=100)
        self.stream = stream
        self.seen: list[tuple[str, dict[str, Any]]] = []

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        context = trace.get_current_span().get_span_context()
        self.seen.append((f"{context.trace_id:032x}", data))
        self.stop()


async def test_cf07_an_event_carries_the_trace_to_its_consumer(
    exporter, redis, stream_names
) -> None:
    provider = telemetry.setup_telemetry(build_settings(), "core-worker", exporter)
    assert provider is not None
    stream = stream_names[0]
    consumer = Recorder(redis, stream)
    await consumer._ensure_group()

    with provider.get_tracer("t").start_as_current_span("request", kind=SpanKind.SERVER) as span:
        await RedisStreamPublisher(redis).enqueue(stream, "email.send", {"to": "a@example.com"})
        producer = f"{span.get_span_context().trace_id:032x}"
    async with asyncio.timeout(5):
        await consumer.run()
    await redis.delete(stream)

    [(seen, data)] = consumer.seen
    assert seen == producer and data["traceparent"].split("-")[1] == producer


async def test_cf07_database_calls_join_the_trace(exporter, migrated_db) -> None:
    provider = telemetry.setup_telemetry(build_settings(), "core-api", exporter)
    assert provider is not None
    engine = create_engine(build_settings())
    telemetry.instrument_engine(engine)

    with provider.get_tracer("t").start_as_current_span("request", kind=SpanKind.SERVER) as span:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        trace_id = span.get_span_context().trace_id
    await engine.dispose()

    queries = [s for s in spans(exporter) if s.context.trace_id == trace_id]
    assert any("SELECT" in s.name for s in queries if s.kind is SpanKind.CLIENT)
