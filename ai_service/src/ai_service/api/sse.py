"""Server-Sent Events helpers shared by the streaming routes (B5 6-1)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

PING_SECONDS = 15  # B5 6-1
PING_FRAME = b": ping\n\n"  # a comment line: browsers ignore it, proxies keep the connection


async def with_keepalive(
    frames: AsyncIterator[bytes], interval: float = PING_SECONDS
) -> AsyncIterator[bytes]:
    """Yield `frames`, adding a ping whenever nothing arrived for `interval` seconds.

    A single task iterates `frames`: a timeout therefore never cancels the work in progress, and
    context variables (tracing) stay the same from one step to the next. Closing this generator
    cancels that task, so a disconnected browser still stops the agent run.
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
