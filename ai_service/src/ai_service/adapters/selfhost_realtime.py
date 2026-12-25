"""SelfhostRealtimeProvider (B6 4-3, ADR 0040): WearAct-480p on Mirra's own GPU service.

`tryon_gpu` runs on Modal (`mirra-wearact-live`, one H100, none while unused). The server opens
a session with the service key and the garment picture; the browser streams its camera as JPEG
frames over the WebSocket of the answer (`ws_url`, carrying a per-session token that expires at
`max_seconds + 120` s), so the service key never reaches it. The service cuts the session off
itself at `max_seconds` from the first returned frame (B1 6-1), ends it on request and reports
the seconds it charged.

A cold service loads the model before it answers (76 to 86 s measured on 2026-12-19,
`docs/evidence/webcam-modal-phase2.md`; 160 s on 2026-12-20), hence the long create timeout;
`warm` starts it while the shopper reads the webcam box.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from ai_service.adapters.realtime_tryon import ProviderSession, RealtimeTryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.images import EXTENSIONS, sniff_content_type
from ai_service.domain.webcam import prompt_kinds, prompt_slots

logger = logging.getLogger(__name__)

MODEL = "wearact-h100"
ERROR = "REALTIME_PROVIDER_ERROR"
# What the browser sends: 832x480 landscape frames, 30 a second. One H100 keeps up with 30 when
# tryon_gpu decodes with TAEHV (30.5 fps measured), with 20 when it uses Wan's own decoder.
FRAME_WIDTH, FRAME_HEIGHT, FRAME_RATE = 832, 480, 30
# tryon_gpu's garment kinds, by the slots of the prompt (domain.webcam.prompt_slots).
CATEGORIES = {
    ("TOP",): "tops",
    ("BOTTOM",): "bottoms",
    ("ONE_PIECE",): "one-pieces",
    ("TOP", "BOTTOM"): "set",
}


def category_for(prompt: str) -> str:
    """The garment kind tryon_gpu dresses with; a top when the prompt names nothing known."""
    return CATEGORIES.get(tuple(prompt_slots(prompt)), "tops")


class SelfhostRealtimeProvider(RealtimeTryOnProvider):
    model_id = f"selfhost:{MODEL}"
    # The longest cold start waited for (create_timeout) plus the first chunk: the sweeper waits
    # this much longer before it takes a session for abandoned.
    startup_seconds = 270

    def __init__(
        self,
        base_url: str,
        service_key: str,
        *,
        create_timeout: float = 240.0,
        timeout: float = 10.0,
        warm_timeout: float = 3.0,
        frame_rate: int = FRAME_RATE,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._create_timeout = create_timeout
        self._warm_timeout = warm_timeout
        self._frame_rate = frame_rate
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Service-Key": service_key},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def create_session(
        self, reference_image: bytes, max_seconds: int, *, prompt: str = ""
    ) -> ProviderSession:
        content_type = sniff_content_type(reference_image)
        files = {"garment": (f"garment.{EXTENSIONS[content_type]}", reference_image, content_type)}
        data = {"category": category_for(prompt), "max_seconds": str(max_seconds)}
        # A set's two garments by name (`top`, `bottom`), so that WearAct dresses both.
        data |= {slot.lower(): kind for slot, kind in prompt_kinds(prompt).items()}
        try:
            # Modal answers a request that waits over 150 s with a 303 to where its result will
            # be; the limit covers the hops together.
            async with asyncio.timeout(self._create_timeout):
                response = await self._client.post(
                    "/v1/sessions",
                    files=files,
                    data=data,
                    timeout=self._create_timeout,
                    follow_redirects=True,
                )
        except (httpx.HTTPError, TimeoutError) as exc:
            raise AppError(ERROR, f"tryon_gpu unreachable: {type(exc).__name__}") from exc
        if response.status_code == 409:
            # One GPU, one session (ADR 0040 item 3): the shopper is not queued.
            raise AppError(ERROR, "tryon_gpu is serving another session")
        if response.is_error:
            raise AppError(ERROR, f"tryon_gpu answered {response.status_code} to the session")
        session = _session(response)
        return ProviderSession(
            ref=session["id"],
            client={
                "provider": "selfhost",
                "model": MODEL,
                "token": session["token"],
                "expires_at": datetime.fromtimestamp(session["expires_at"], UTC).isoformat(),
                "ws_url": session["ws_url"],
                "fps": self._frame_rate,
                "width": FRAME_WIDTH,
                "height": FRAME_HEIGHT,
            },
        )

    async def stop_session(self, ref: str) -> None:
        try:
            response = await self._client.post(f"/v1/sessions/{ref}/end")
        except httpx.HTTPError as exc:
            raise AppError(ERROR, f"tryon_gpu unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            # Pruned an hour after it ended, or a restarted container: nothing to stop.
            logger.debug("tryon_gpu session %s: end answered 404", ref)
            return
        if response.is_error:
            raise AppError(ERROR, f"tryon_gpu answered {response.status_code} to the end")

    async def used_seconds(self, ref: str) -> int | None:
        try:
            response = await self._client.get(f"/v1/sessions/{ref}")
        except httpx.HTTPError as exc:
            raise AppError(ERROR, f"tryon_gpu unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            return None  # the browser's figure is charged
        if response.is_error:
            raise AppError(ERROR, f"tryon_gpu answered {response.status_code} to the read")
        try:
            seconds = response.json()["used_seconds"]
        except (ValueError, KeyError, TypeError) as exc:
            raise AppError(ERROR, "tryon_gpu's session read has no used_seconds") from exc
        if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0:
            raise AppError(ERROR, "tryon_gpu's used_seconds is not a whole number")
        return seconds

    async def warm(self) -> None:
        """Fire and forget: Modal starts the container for the request even when we stop
        waiting for it (measured 2026-12-19), so a short timeout is the normal outcome."""
        try:
            response = await self._client.post("/v1/warm", timeout=self._warm_timeout)
        except httpx.TimeoutException:
            return
        except httpx.HTTPError as exc:
            logger.warning("tryon_gpu warm-up failed: %s", type(exc).__name__)
            return
        if response.is_error:
            logger.warning("tryon_gpu answered %s to the warm-up", response.status_code)


def _session(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
        if not isinstance(data, dict):
            raise TypeError("not an object")
        for key in ("id", "token", "ws_url"):
            if not isinstance(data[key], str):
                raise TypeError(f"{key} is not a string")
        if isinstance(data["expires_at"], bool) or not isinstance(data["expires_at"], int):
            raise TypeError("expires_at is not a whole number")
    except (ValueError, KeyError, TypeError) as exc:
        raise AppError(ERROR, "tryon_gpu's session answer is incomplete") from exc
    return data
