"""OT-01..OT-03: one trace follows a request into core calls and into the worker."""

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

from ai_service.adapters.trace_store import LangfuseTraceStore
from ai_service.core import telemetry
from ai_service.core.db import create_engine
from ai_service.core.jobs import RedisStreamPublisher
from ai_service.core.streams import StreamConsumer
from ai_service.main import create_app
from tests.conftest import build_settings

pytestmark = pytest.mark.integration

TRACE_ID = "0af7651916cd43dd8448eb211c80319c"
INCOMING = f"00-{TRACE_ID}-b7ad6b7169203331-01"
UNREACHABLE = "http://127.0.0.1:9/core"


@pytest.fixture
def exporter() -> Iterator[InMemorySpanExporter]:
    yield InMemorySpanExporter()
    telemetry.shutdown_telemetry()


def spans(exporter: InMemorySpanExporter) -> list:
    assert telemetry._provider is not None
    telemetry._provider.force_flush()
    return list(exporter.get_finished_spans())


async def test_ot01_a_request_continues_the_trace_into_core_calls(settings, exporter) -> None:
    app = create_app(settings, span_exporter=exporter)
    forwarded: list[str] = []

    @app.get("/ai/v1/probe")
    async def probe() -> dict[str, str]:
        async with httpx.AsyncClient() as client:
            try:
                await client.get(UNREACHABLE)
            except httpx.ConnectError as exc:
                forwarded.append(exc.request.headers["traceparent"])
        return {}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.get("/ai/v1/probe", headers={"traceparent": INCOMING})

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


async def test_ot02_the_worker_continues_the_trace_of_the_event(
    settings, exporter, redis, stream_names
) -> None:
    provider = telemetry.setup_telemetry(settings, "ai-worker", exporter)
    assert provider is not None
    stream = stream_names[0]
    consumer = Recorder(redis, stream)
    await consumer._ensure_group()

    with provider.get_tracer("t").start_as_current_span("request", kind=SpanKind.SERVER) as span:
        await RedisStreamPublisher(redis).enqueue(stream, "job.created", {"job_id": "1"})
        producer = f"{span.get_span_context().trace_id:032x}"
    async with asyncio.timeout(5):
        await consumer.run()
    await redis.delete(stream)

    [(seen, data)] = consumer.seen
    assert seen == producer and data["traceparent"].split("-")[1] == producer
    [process] = [s for s in spans(exporter) if s.kind is SpanKind.CONSUMER]
    assert process.parent is not None and process.name == f"{stream} process"


async def test_ot02_polling_starts_no_trace(settings, exporter, redis) -> None:
    telemetry.setup_telemetry(settings, "ai-worker", exporter)
    await redis.ping()
    assert spans(exporter) == []


async def test_ot02_database_calls_join_the_trace(settings, exporter, migrated_db) -> None:
    provider = telemetry.setup_telemetry(settings, "ai-service", exporter)
    assert provider is not None
    engine = create_engine(build_settings())
    telemetry.instrument_engine(engine)

    with provider.get_tracer("t").start_as_current_span("request", kind=SpanKind.SERVER) as span:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        trace_id = span.get_span_context().trace_id
    await engine.dispose()

    statements = [
        s for s in spans(exporter) if s.kind is SpanKind.CLIENT and s.context.trace_id == trace_id
    ]
    assert any("SELECT" in s.name for s in statements)


def test_ot03_no_endpoint_means_no_tracing_and_no_global_provider(settings) -> None:
    assert telemetry.setup_telemetry(settings, "ai-service") is None
    data: dict[str, Any] = {}
    telemetry.inject_trace_context(data)
    assert data == {}


def test_ot03_langfuse_keeps_its_spans_to_itself() -> None:
    before = trace.get_tracer_provider()
    store = LangfuseTraceStore("pk-lf-ot03", "sk-lf-ot03", "https://example.invalid", "test")
    store.shutdown()
    assert trace.get_tracer_provider() is before
    assert type(before).__name__ == "ProxyTracerProvider"  # nobody registered a global one
