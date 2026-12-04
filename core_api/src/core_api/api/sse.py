"""Server-Sent Events: framing, keep-alive and the response of a streaming route (B5 6-1), after
`ai_service/api/sse.py`."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any, Protocol

from fastapi.responses import StreamingResponse


class SseEvent(Protocol):
    """services.payments.PaymentEvent."""

    @property
    def type(self) -> str: ...

    @property
    def data(self) -> dict[str, Any]: ...


PING_SECONDS = 15.0  # B5 6-1
PING_FRAME = b": ping\n\n"  # a comment line: browsers ignore it, proxies keep the connection


async def with_keepalive(frames: AsyncIterator[bytes], interval: float) -> AsyncIterator[bytes]:
    """Yield `frames`, adding a ping whenever nothing arrived for `interval` seconds.

    A single task iterates `frames`, so a timeout never cancels the work in progress. Closing this
    generator cancels that task, so a disconnected browser stops the subscription.
    """
    queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=1)

    async def produce() -> None:
        try:
            async for frame in frames:
                await queue.put(frame)
        except Exception:
            await queue.put(None)  # wake the consumer; awaiting the task re-raises
            raise
        await queue.put(None)

    producer = asyncio.create_task(produce())
    try:
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), interval)
            except TimeoutError:
                yield PING_FRAME
                continue
            if frame is None:
                break
            yield frame
        await producer
    finally:
        if not producer.done():
            producer.cancel()
            with suppress(asyncio.CancelledError):
                await producer


def encode_event(event: SseEvent) -> bytes:
    """One SSE frame. json.dumps escapes newlines, so `data` always stays on one line."""
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event.type}\ndata: {data}\n\n".encode()


async def event_stream(
    events: AsyncIterator[SseEvent], ping_seconds: float | None = None
) -> StreamingResponse:
    """Prime the generator first: its pre-stream checks run now, so a 401/404/410 raised there is
    a problem+json response, not an error inside an already-started 200 stream."""
    first = await anext(events)

    async def frames() -> AsyncIterator[bytes]:
        yield encode_event(first)
        async for event in events:
            yield encode_event(event)

    return StreamingResponse(
        with_keepalive(frames(), PING_SECONDS if ping_seconds is None else ping_seconds),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
