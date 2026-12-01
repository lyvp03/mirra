"""General per-IP rate limit on the public endpoints (B5 1-5).

A fixed one-minute window counted in Redis. Pure ASGI, so SSE responses are never buffered.
Stricter limits for the sign-in endpoints come with them (roadmap C1).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from redis.exceptions import RedisError
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from core_api.core.errors import problem_response
from core_api.core.service_key import HEADER, is_service_key

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        prefix: str,
        per_minute: int,
        error_type_base_url: str,
        service_key: str = "",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.app = app
        self._prefix = f"{prefix}/"
        self._limit = per_minute
        self._base_url = error_type_base_url
        self._clock = clock
        self._service_key = service_key

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] == "OPTIONS"
            or not scope["path"].startswith(self._prefix)
            # ai_service calls for every visitor who chats, from one address (ADR 0018).
            or is_service_key(Headers(scope=scope).get(HEADER), self._service_key)
        ):
            await self.app(scope, receive, send)
            return
        now = self._clock()
        if await self._count(scope, int(now // WINDOW_SECONDS)) <= self._limit:
            await self.app(scope, receive, send)
            return
        retry_after = WINDOW_SECONDS - int(now % WINDOW_SECONDS)
        response = problem_response(
            self._base_url,
            "RATE_LIMITED",
            "Too many requests",
            headers={"Retry-After": str(retry_after)},
        )
        await response(scope, receive, send)

    async def _count(self, scope: Scope, window: int) -> int:
        """Requests of this client in the window, this one included. 0 when Redis fails."""
        # Behind the reverse proxy, uvicorn puts the real address here (--proxy-headers).
        client = scope.get("client")
        key = f"core:rate:{client[0] if client else 'unknown'}:{window}"
        try:
            async with scope["app"].state.redis.pipeline(transaction=True) as pipeline:
                pipeline.incr(key)
                pipeline.expire(key, WINDOW_SECONDS)
                count, _ = await pipeline.execute()
        except (RedisError, OSError):
            # Open on purpose: a broken limiter must not take the service down.
            logger.warning("Rate limit unavailable, request allowed", exc_info=True)
            return 0
        return int(count)
