"""What a span may say before it leaves for Jaeger: no personal data.

Staff search orders by phone or email, so a query string can hold either; a database error quotes
the row it refused. Every span passes here, whichever library made it: the values of a query
string are dropped (the names stay), emails and phone numbers are masked wherever they stand.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.trace import Status

REDACTED = "REDACTED"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+84|84|0)[35789](?:[\s.-]?\d){8}(?!\d)")  # Vietnamese mobiles
_URL_QUERY = re.compile(r"(https?://[^\s?'\"]*)\?([^\s#'\"]*)")


def mask_contacts(text: str) -> str:
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def redact_query(query: str) -> str:
    """`q=0912345678&page=2` becomes `q=REDACTED&page=REDACTED`."""
    parts = (part.partition("=") for part in query.split("&") if part)
    return "&".join(f"{name}={REDACTED}" if equals else REDACTED for name, equals, _ in parts)


def redact_text(text: str) -> str:
    """Free text: the query of any address in it, then emails and phone numbers."""
    return mask_contacts(_URL_QUERY.sub(lambda m: f"{m[1]}?{redact_query(m[2])}", text))


def _redact_value(key: str, value: Any) -> Any:
    if isinstance(value, str):
        return redact_query(value) if key == "url.query" else redact_text(value)
    if isinstance(value, Sequence) and not isinstance(value, bytes):
        return tuple(_redact_value(key, item) for item in value)
    return value


def _redact_attributes(attributes: Mapping[str, Any] | None) -> dict[str, Any]:
    return {key: _redact_value(key, value) for key, value in (attributes or {}).items()}


def redact_span(span: ReadableSpan) -> ReadableSpan:
    """A copy to export; the ended span itself cannot be changed."""
    status = span.status
    if status.description:
        status = Status(status.status_code, redact_text(status.description))
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=_redact_attributes(span.attributes),
        events=[Event(e.name, _redact_attributes(e.attributes), e.timestamp) for e in span.events],
        links=span.links,
        kind=span.kind,
        status=status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


class RedactingSpanExporter(SpanExporter):
    """Hands redacted copies to the real exporter."""

    def __init__(self, exporter: SpanExporter) -> None:
        self._exporter = exporter

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._exporter.export([redact_span(span) for span in spans])

    def shutdown(self) -> None:
        self._exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._exporter.force_flush(timeout_millis)
