"""RealtimeTryOnProvider (B6 4-3): the browser streams straight to this service (WebRTC); the
server only opens, limits and stops sessions. The real adapter follows roadmap track P."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProviderSession:
    ref: str  # webcam_sessions.provider_session_ref
    client: dict[str, Any]  # what the browser needs to connect, e.g. a short-lived token


class RealtimeTryOnProvider(ABC):
    model_id: str = "unknown:webcam"  # key of cost records and unit prices (per second)

    @abstractmethod
    async def create_session(self, reference_image: bytes, max_seconds: int) -> ProviderSession: ...

    @abstractmethod
    async def stop_session(self, ref: str) -> None:
        """No error when the session already ended."""

    @abstractmethod
    async def used_seconds(self, ref: str) -> int | None:
        """The provider's own figure, or None when it has none."""

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""
