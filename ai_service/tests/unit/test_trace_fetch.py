"""OB-06: Langfuse observations become the admin viewer's spans; failures mean "no trace"."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from langfuse.api import ObservationLevel

from ai_service.adapters.trace_store import MAX_IO_CHARS, LangfuseTraceStore, NullTraceStore

START = datetime(2026, 11, 20, tzinfo=UTC)


def observation(id: str, offset: int, **values):
    fields = {
        "parent_observation_id": None,
        "type": "GENERATION",
        "name": id,
        "latency": None,
        "model": None,
        "usage_details": None,
        "total_cost": None,
        "level": None,
        "status_message": None,
        "input": None,
        "output": None,
    }
    return SimpleNamespace(id=id, start_time=START + timedelta(seconds=offset), **fields | values)


class StubClient:
    def __init__(self, answer) -> None:
        self.answer = answer
        self.asked: dict = {}
        self.async_api = SimpleNamespace(observations=SimpleNamespace(get_many=self.get_many))

    async def get_many(self, **kwargs):
        self.asked = kwargs
        if isinstance(self.answer, Exception):
            raise self.answer
        return SimpleNamespace(data=self.answer)

    def get_trace_url(self, trace_id: str) -> str:
        return f"https://langfuse.example/{trace_id}"

    def shutdown(self) -> None:
        pass


def store(answer) -> tuple[LangfuseTraceStore, StubClient]:
    trace_store = LangfuseTraceStore("pk-lf-test", "sk-lf-test", "https://example.invalid", "test")
    trace_store.shutdown()
    trace_store._client = stub = StubClient(answer)
    return trace_store, stub


async def test_ob06_spans_are_mapped_oldest_first() -> None:
    later = observation(
        "answer",
        2,
        latency=1.2345,
        model="gpt",
        usage_details={
            "input": 3,
            "input_cache_read": 7,
            "output": 2,
            "output_reasoning": 1,
            "total": 13,
        },
        total_cost=0.001,
        level=ObservationLevel.WARNING,
        output="x" * (MAX_IO_CHARS + 5),
    )
    trace_store, stub = store([later, observation("scope", 1, type="GUARDRAIL")])

    trace = await trace_store.fetch_trace("abc")

    assert trace is not None and trace.url == "https://langfuse.example/abc"
    assert stub.asked["trace_id"] == "abc" and "usage" in stub.asked["fields"]
    assert [s.id for s in trace.spans] == ["scope", "answer"]
    span = trace.spans[1]
    assert (span.latency_ms, span.input_tokens, span.output_tokens) == (1234, 10, 3)
    assert (span.level, span.cost_usd) == ("WARNING", 0.001)
    assert len(span.output) == MAX_IO_CHARS + 1


@pytest.mark.parametrize("answer", [[], RuntimeError("down"), TimeoutError()])
async def test_ob06_nothing_to_show(answer) -> None:
    trace_store, _ = store(answer)
    assert await trace_store.fetch_trace("abc") is None


async def test_ob06_no_tracing_configured() -> None:
    assert await NullTraceStore().fetch_trace("abc") is None
