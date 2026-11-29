"""TryOnProvider (B6 4-2, 6-1): the external try-on service, chosen by configuration.

The paid or self-hosted adapter follows the provider benchmark (roadmap track P, M9).
`supports_webhook` is an addition to B6: without a webhook the worker polls `fetch_result`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

from ai_service.domain.tryon import ProviderResult


class TryOnProvider(ABC):
    model_id: str = "unknown:tryon"  # key of cost records and unit prices
    supports_webhook: bool = True

    @abstractmethod
    async def submit_image(self, person: bytes, garment: bytes, callback_url: str) -> str:
        """Start an image try-on; returns the provider's job id."""

    @abstractmethod
    async def submit_video(self, image: bytes, callback_url: str) -> str: ...

    @abstractmethod
    def parse_callback(self, body: bytes, headers: Mapping[str, str]) -> ProviderResult:
        """AppError INVALID_SIGNATURE when the callback is not from the provider (B5 2-5)."""

    @abstractmethod
    async def fetch_result(self, ref: str) -> ProviderResult: ...

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""
