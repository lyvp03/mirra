"""OpenTelemetry traces to Jaeger (B5 6-4, B3 5-2). Off unless an OTLP endpoint is set.

- The provider is passed around, never registered globally: Langfuse spans carry chat text and
  must not reach Jaeger (Langfuse has its own provider, see adapters.trace_store).
- A trace starts only at an incoming request or a stream message. Client calls outside one (the
  worker polling Redis, nightly jobs) are not recorded.
- Spans leave without personal data (core.span_privacy).
- `traceparent` (W3C) is read from requests, sent with httpx calls and carried in stream events.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.sampling import Decision, ParentBased, Sampler, SamplingResult
from opentelemetry.trace import Link, SpanKind, TraceState
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.util.types import Attributes
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_service.core.config import Settings
from ai_service.core.span_privacy import RedactingSpanExporter

_ENTRY_KINDS = (SpanKind.SERVER, SpanKind.CONSUMER)
_PROPAGATOR = TraceContextTextMapPropagator()
_provider: TracerProvider | None = None


class EntryPointSampler(Sampler):
    """Root decision: record a new trace only for an incoming request or message."""

    def should_sample(
        self,
        parent_context: Context | None,
        trace_id: int,
        name: str,
        kind: SpanKind | None = None,
        attributes: Attributes = None,
        links: Sequence[Link] | None = None,
        trace_state: TraceState | None = None,
    ) -> SamplingResult:
        if kind in _ENTRY_KINDS:
            return SamplingResult(Decision.RECORD_AND_SAMPLE, attributes, trace_state)
        return SamplingResult(Decision.DROP, None, trace_state)

    def get_description(self) -> str:
        return "EntryPoints"


def setup_telemetry(
    settings: Settings, service_name: str, exporter: SpanExporter | None = None
) -> TracerProvider | None:
    """Start tracing for this process; None when no endpoint (and no `exporter`) is given."""
    global _provider
    if exporter is None:
        endpoint = settings.otel_exporter_otlp_endpoint
        if not endpoint:
            return None
        exporter = OTLPSpanExporter(endpoint=endpoint, insecure=endpoint.startswith("http://"))
    resource = Resource.create({SERVICE_NAME: settings.otel_service_name or service_name})
    _provider = TracerProvider(resource=resource, sampler=ParentBased(EntryPointSampler()))
    _provider.add_span_processor(BatchSpanProcessor(RedactingSpanExporter(exporter)))
    HTTPXClientInstrumentor().instrument(tracer_provider=_provider)
    RedisInstrumentor().instrument(tracer_provider=_provider)
    return _provider


def instrument_engine(engine: AsyncEngine) -> None:
    if _provider is not None:
        # The released instrumentor declares sqlalchemy < 2.1 and would silently do nothing with
        # 2.1; it only uses the cursor events, which work (OT-02 checks it).
        SQLAlchemyInstrumentor().instrument(
            engine=engine.sync_engine, tracer_provider=_provider, skip_dep_check=True
        )


def shutdown_telemetry() -> None:
    """Send the buffered spans and undo the instrumentation. Safe when tracing is off."""
    global _provider
    if _provider is None:
        return
    for instrumentor in (HTTPXClientInstrumentor(), RedisInstrumentor(), SQLAlchemyInstrumentor()):
        if instrumentor.is_instrumented_by_opentelemetry:
            instrumentor.uninstrument()
    _provider.shutdown()
    _provider = None


def inject_trace_context(data: dict[str, Any]) -> None:
    """Add `traceparent` of the current span, if there is one, to a stream event."""
    _PROPAGATOR.inject(data)


@contextmanager
def consumer_span(stream: str, type: str, data: dict[str, Any]) -> Iterator[None]:
    """Continue the producer's trace while one stream message is handled (B5 6-4)."""
    if _provider is None:
        yield
        return
    with _provider.get_tracer(__name__).start_as_current_span(
        f"{stream} process",
        context=_PROPAGATOR.extract(data),
        kind=SpanKind.CONSUMER,
        attributes={"messaging.destination.name": stream, "messaging.message.type": type},
    ):
        yield
