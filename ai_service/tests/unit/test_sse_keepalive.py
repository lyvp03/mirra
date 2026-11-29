"""SSE keep-alive (B5 6-1): a `: ping` comment every 15 s while a stream is idle."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextvars import ContextVar

import pytest

from ai_service.api.sse import PING_FRAME, PING_SECONDS, with_keepalive

# Ping interval used by the tests, seconds. Must stay well above asyncio's clock resolution
# (about 16 ms on Windows), or a timer can expire before the source gets to run.
FAST = 0.05


async def frames_from(*steps: bytes | float) -> AsyncIterator[bytes]:
    """bytes -> yield it; float -> stay silent for that long."""
    for step in steps:
        if isinstance(step, float):
            await asyncio.sleep(step)
        else:
            yield step


async def collect(source: AsyncIterator[bytes], interval: float) -> list[bytes]:
    return [frame async for frame in with_keepalive(source, interval)]


def test_ping_frame_is_an_sse_comment_every_15_seconds() -> None:
    assert PING_SECONDS == 15
    assert PING_FRAME == b": ping\n\n"


async def test_fast_stream_passes_through_unchanged() -> None:
    assert await collect(frames_from(b"a", b"b", b"c"), interval=5) == [b"a", b"b", b"c"]


async def test_idle_stream_gets_pings_between_frames() -> None:
    out = await collect(frames_from(b"a", FAST * 8, b"b"), interval=FAST)
    assert out[0] == b"a" and out[-1] == b"b"
    assert len(out) > 2
    assert set(out[1:-1]) == {PING_FRAME}


async def test_source_error_reaches_the_consumer_after_earlier_frames() -> None:
    async def failing() -> AsyncIterator[bytes]:
        yield b"a"
        raise RuntimeError("boom")

    seen: list[bytes] = []
    with pytest.raises(RuntimeError, match="boom"):
        async for frame in with_keepalive(failing(), 5):
            seen.append(frame)
    assert seen == [b"a"]


async def test_closing_the_stream_stops_the_source() -> None:
    stopped = asyncio.Event()

    async def endless() -> AsyncIterator[bytes]:
        try:
            yield b"a"
            await asyncio.sleep(60)
        finally:
            stopped.set()

    stream = with_keepalive(endless(), FAST)
    assert await anext(stream) == b"a"
    assert await anext(stream) == PING_FRAME  # the source is now waiting
    await stream.aclose()  # the browser went away
    assert stopped.is_set()


async def test_source_keeps_one_context_across_its_steps() -> None:
    # Tracing relies on contextvars: every step of the source must run in the same context.
    current: ContextVar[str] = ContextVar("current", default="unset")

    async def traced() -> AsyncIterator[bytes]:
        current.set("turn")
        yield current.get().encode()
        await asyncio.sleep(FAST * 3)
        yield current.get().encode()

    frames = [f for f in await collect(traced(), FAST) if f != PING_FRAME]
    assert frames == [b"turn", b"turn"]
