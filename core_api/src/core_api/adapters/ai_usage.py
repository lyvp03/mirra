"""AiUsageClient (B6 3-4 <<interface>>): ai_service's usage numbers for the report (B5 4-3).
`HttpAiUsageClient` calls `/internal/v1/usage/summary` with core's own key (D19); any failure
answers None, so the report still shows the sales part (UC26 2a). `FakeAiUsageClient` is for
tests."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from datetime import date
from typing import Any

import httpx

logger = logging.getLogger(__name__)

AI_USAGE_PATH = "/internal/v1/usage/summary"
AI_TIMEOUT_SECONDS = 3.0
SERVICE_KEY_HEADER = "X-Service-Key"


class AiUsageClient(ABC):
    @abstractmethod
    async def usage_summary(self, start: date, end: date) -> dict[str, Any] | None:
        """The JSON object ai_service answered, or None when it could not be had."""


class HttpAiUsageClient(AiUsageClient):
    def __init__(
        self,
        base_url: str,
        service_key: str,
        client: httpx.AsyncClient | None = None,
        timeout: float = AI_TIMEOUT_SECONDS,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._key = service_key
        self._client = client
        self._timeout = timeout

    async def usage_summary(self, start: date, end: date) -> dict[str, Any] | None:
        if not self._base_url:
            return None  # AI_SERVICE_URL is not set
        params = {"from": start.isoformat(), "to": end.isoformat()}
        headers = {SERVICE_KEY_HEADER: self._key}
        url = self._base_url + AI_USAGE_PATH
        try:
            # The trace context goes with the call when tracing is on (HTTPX instrumentation).
            if self._client is not None:
                response = await self._client.get(
                    url, params=params, headers=headers, timeout=self._timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.get(url, params=params, headers=headers)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("ai_service usage summary unavailable: %s", type(exc).__name__)
            return None
        return body if isinstance(body, dict) else None


class FakeAiUsageClient(AiUsageClient):
    """Answers what it was given (None: ai_service is down), after `delay` seconds."""

    def __init__(self, answer: dict[str, Any] | None = None, delay: float = 0.0) -> None:
        self.answer = answer
        self.delay = delay
        self.calls: list[tuple[date, date]] = []

    async def usage_summary(self, start: date, end: date) -> dict[str, Any] | None:
        self.calls.append((start, end))
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.answer
