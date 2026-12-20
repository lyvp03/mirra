"""Download a product's try-on reference image (`tryon_image_url`, B5 4-2) from the public
`products` bucket."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

import httpx

from ai_service.core.errors import AppError

MAX_GARMENT_BYTES = 10 * 1024 * 1024


class ImageFetcher(ABC):
    @abstractmethod
    async def fetch(self, url: str) -> bytes:
        """AppError NOT_FOUND when there is no such image; INTERNAL_ERROR for a passing failure."""

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""


class HttpImageFetcher(ImageFetcher):
    """`rewrites` maps a URL prefix to the one this service reaches the same file at: a
    product photo carries the browser's MinIO host, which inside a container may be the
    container itself (127.0.0.1 in the local compose stack)."""

    def __init__(
        self,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        rewrites: Mapping[str, str] | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._rewrites = dict(rewrites or {})

    def _reachable(self, url: str) -> str:
        for public, internal in self._rewrites.items():
            if url.startswith(public):
                return internal + url[len(public) :]
        return url

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, url: str) -> bytes:
        try:
            async with self._client.stream("GET", self._reachable(url)) as response:
                if response.status_code == 404:
                    raise AppError("NOT_FOUND", f"No image at {url}")
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_GARMENT_BYTES:
                        raise AppError("FILE_TOO_LARGE", f"Image at {url} is too large")
        except httpx.HTTPError as exc:
            raise AppError("INTERNAL_ERROR", f"Cannot fetch {url}: {type(exc).__name__}") from exc
        return bytes(data)
