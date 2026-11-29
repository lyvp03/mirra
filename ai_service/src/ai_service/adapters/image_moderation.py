"""ImageModerator (ADR 0014, UC12.2): is an uploaded photo sensitive?

OpenAI's moderation endpoint (free) judges images for sexual content, graphic violence and
self-harm; its `sexual/minors` category covers text only.
"""

from __future__ import annotations

import base64
from abc import ABC, abstractmethod

import httpx

OPENAI_BASE_URL = "https://api.openai.com/v1"
# Categories that refuse a photo. Plain "violence" is left out: it fires on ordinary poses.
BLOCKED_CATEGORIES = (
    "sexual",
    "violence/graphic",
    "self-harm",
    "self-harm/intent",
    "self-harm/instructions",
)
ATTEMPTS = 2


class ModerationUnavailable(Exception):
    """The photo could not be judged."""


class ImageModerator(ABC):
    @abstractmethod
    async def sensitive_categories(self, jpeg: bytes) -> list[str]:
        """Why the picture is sensitive, empty when it is fine. ModerationUnavailable when it
        cannot be judged."""

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""


class NoImageModerator(ImageModerator):
    """PHOTO_MODERATION=off: every photo passes."""

    async def sensitive_categories(self, jpeg: bytes) -> list[str]:
        return []


class UnconfiguredImageModerator(ImageModerator):
    """Moderation is wanted but has no key: no photo can be accepted."""

    async def sensitive_categories(self, jpeg: bytes) -> list[str]:
        raise ModerationUnavailable("PHOTO_MODERATION=openai needs OPENAI_API_KEY")


class OpenAIImageModerator(ImageModerator):
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = OPENAI_BASE_URL,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._model = model
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def sensitive_categories(self, jpeg: bytes) -> list[str]:
        url = f"data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}"
        body = {"model": self._model, "input": [{"type": "image_url", "image_url": {"url": url}}]}
        response = await self._post(body)
        try:
            categories = response.json()["results"][0]["categories"]
            # A missing category means the answer is not what we think it is.
            return [name for name in BLOCKED_CATEGORIES if categories[name]]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModerationUnavailable(f"Unexpected moderation answer: {exc!r}") from exc

    async def _post(self, body: dict) -> httpx.Response:
        """One retry for a transport error, a rate limit or a server error."""
        problem = ""
        for _ in range(ATTEMPTS):
            try:
                response = await self._client.post("/moderations", json=body)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
                continue
            if response.is_success:
                return response
            problem = f"status {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        raise ModerationUnavailable(f"Moderation failed: {problem}")
