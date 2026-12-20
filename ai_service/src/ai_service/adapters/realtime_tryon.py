"""RealtimeTryOnProvider (B6 4-3): the browser streams straight to this service (WebRTC); the
server only opens, limits and stops sessions. The real adapters are `IkawnRealtimeProvider`
(ADR 0033), `DecartRealtimeProvider` (roadmap track P, ADR 0023) and `SelfhostRealtimeProvider`
(ADR 0040: WearAct on Modal, streamed over a WebSocket instead of WebRTC)."""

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
    # How long the provider may need between the session's creation and its first frame. The
    # sweeper leaves a session open this much longer, since `started_at` is the creation.
    startup_seconds: int = 0

    @abstractmethod
    async def create_session(
        self, reference_image: bytes, max_seconds: int, *, prompt: str = ""
    ) -> ProviderSession:
        """`prompt` tells the provider what to swap (domain.webcam.garment_prompt); a provider
        that needs none ignores it."""

    @abstractmethod
    async def stop_session(self, ref: str) -> None:
        """No error when the session already ended."""

    @abstractmethod
    async def used_seconds(self, ref: str) -> int | None:
        """The provider's own figure, or None when it has none."""

    async def warm(self) -> None:  # noqa: B027 - default: nothing to warm
        """Start the provider's machine ahead of a session, without waiting (ADR 0040 item 5,
        option C). Only a provider that starts cold does anything."""

    async def aclose(self) -> None:  # noqa: B027 - default: nothing to release
        """Release HTTP clients."""
