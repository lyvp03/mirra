"""TryOnProvider (B6 4-2, 6-1): the external try-on service, chosen by configuration.

The real adapters are `FashnTryOnProvider` (roadmap track P, ADR 0023) and
`OpenAITryOnProvider` (ADR 0041). Additions to B6: `synchronous` (the picture is ready when
`submit_image` returns, so the runner applies it at once) and `supports_video` (ADR 0041);
`supports_webhook` (without it the worker polls `fetch_result`), the `query` of the callback
(providers that do not sign webhooks are checked by a secret in the callback URL) and
`resolve` (a provider that answers with a URL downloads the file before the result is applied).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

from ai_service.domain.tryon import ProviderResult


class TryOnProvider(ABC):
    model_id: str = "unknown:tryon"  # key of cost records and unit prices
    supports_webhook: bool = True
    synchronous: bool = False
    supports_video: bool = True

    @abstractmethod
    async def submit_image(self, person: bytes, garment: bytes, callback_url: str) -> str:
        """Start an image try-on; returns the provider's job id."""

    @abstractmethod
    async def submit_video(self, image: bytes, callback_url: str) -> str: ...

    @abstractmethod
    def parse_callback(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> ProviderResult:
        """AppError INVALID_SIGNATURE when the callback is not from the provider (B5 2-5).
        `query`: the callback request's query parameters."""

    @abstractmethod
    async def fetch_result(self, ref: str) -> ProviderResult:
        """The job's state now, with its file already downloaded when it is COMPLETED."""

    async def resolve(self, result: ProviderResult) -> ProviderResult:
        """Download `media_url` into `media`; the default has nothing to download."""
        return result

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""
