"""OT-04: no phone number, email or search text leaves in a span (core.span_privacy)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode

from ai_service.core import telemetry
from ai_service.core.span_privacy import RedactingSpanExporter, redact_query, redact_text
from ai_service.main import create_app
from tests.conftest import build_settings

PHONE, EMAIL = "0912345678", "thuha.ng@gmail.com"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("q=0912345678&page_size=10", "q=REDACTED&page_size=REDACTED"),
        ("q=a%40b.com", "q=REDACTED"),
        ("q=", "q=REDACTED"),
        ("0912345678", "REDACTED"),
        ("", ""),
    ],
)
def test_ot04_query_values_are_dropped(query: str, expected: str) -> None:
    assert redact_query(query) == expected


def test_ot04_text_keeps_what_is_not_personal() -> None:
    url = "http://core/admin/orders?q=Nguyen%20Ha"
    error = f"Client error '404' for url '{url}' ({EMAIL}, {PHONE})"

    assert redact_text(error) == (
        "Client error '404' for url 'http://core/admin/orders?q=REDACTED' ([email], [phone])"
    )
    assert redact_text("SELECT 1 WHERE id = $1") == "SELECT 1 WHERE id = $1"


def test_ot04_the_whole_span_is_redacted_and_keeps_its_identity() -> None:
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(RedactingSpanExporter(memory)))

    with provider.get_tracer("t").start_as_current_span("INSERT") as span:
        span.set_attribute("http.url", f"http://core/admin/orders?q={PHONE}")
        span.set_attribute("http.status_code", 409)
        span.set_attribute("to", [EMAIL])
        span.record_exception(ValueError(f"Key (email)=({EMAIL}) already exists"))
        span.set_status(Status(StatusCode.ERROR, f"Key (email)=({EMAIL}) already exists"))

    [sent] = memory.get_finished_spans()
    assert PHONE not in sent.to_json() and EMAIL not in sent.to_json()
    assert sent.context == span.get_span_context() and sent.name == "INSERT"
    assert sent.attributes["http.url"] == "http://core/admin/orders?q=REDACTED"
    assert sent.attributes["http.status_code"] == 409
    assert sent.status.status_code is StatusCode.ERROR
    assert sent.events[0].attributes["exception.message"] == "Key (email)=([email]) already exists"
    assert sent.start_time == span.start_time and sent.end_time == span.end_time


def test_ot04_a_request_is_traced_without_its_search_text() -> None:
    memory = InMemorySpanExporter()
    app = create_app(build_settings(), span_exporter=memory)
    try:
        TestClient(app).get(f"/ai/v1/none?q={PHONE}")
        assert telemetry._provider is not None
        telemetry._provider.force_flush()
    finally:
        telemetry.shutdown_telemetry()

    [request] = memory.get_finished_spans()
    assert request.attributes["url.query"] == "q=REDACTED"
    assert PHONE not in request.to_json()
