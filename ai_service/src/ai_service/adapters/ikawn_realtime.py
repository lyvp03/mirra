"""IkawnRealtimeProvider (B6 4-3, ADR 0033): iKawn Mirror live try-on (`mirror-1`).

The server creates a session with the permanent key and hands iKawn's whole answer to the
browser, whose SDK (`https://api.ikawn.com/sdk/mirror.js`) streams the camera over LiveKit with
the session's scoped token and uploads the garment picture itself (`referenceImage`). So, as for
Decart, the server stores the reference image behind a presigned URL.

Unlike Decart, iKawn has no duration cap at creation: `stop_session` really ends the session
(`POST /sessions/{id}/end`), and the server-side cut-off of B1 6-1 is the browser timer plus the
sweeper's stop. iKawn reports usage per session (`GET /sessions/{id}`), but the field names are
not published; the ones read here are the candidates seen in the docs and the SDK, and when none
is present the browser's figure is charged as before.
Docs read 2026-12-09: platform.ikawn.com/documentation (api-reference, session-lifecycle,
usage-billing, errors) and the SDK release `sdk/releases/ffab24ae90968f8a/mirror.js`.
"""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any, Literal
from uuid import uuid4

import httpx

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import ProviderSession, RealtimeTryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.images import EXTENSIONS, sniff_content_type

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.ikawn.com/v1"
IMAGE_URL_GRACE = 120  # the presigned garment URL outlives the session by this much
ERROR = "REALTIME_PROVIDER_ERROR"
# iKawn: "retry with backoff and the same Idempotency-Key" (409 pending allocation, 502-504).
RETRY_STATUSES = frozenset({409, 502, 503, 504})
ATTEMPTS = 3
# Usage fields, in the order tried: seconds first, then credits over the per-second rate.
# `usage_seconds` is what the real service sends (first session, 2026-12-10); the rest are kept
# as fallbacks from the docs.
SECONDS_FIELDS = ("usage_seconds", "used_seconds", "billable_seconds", "active_seconds")

IkawnModel = Literal["mirror-1", "mirror-pro-1"]


class IkawnRealtimeProvider(RealtimeTryOnProvider):
    # Allocation, garment upload and warm-up: 15 to 25 s measured on 2026-12-10; the web waits
    # the same 60 s for the first frame (IKAWN_FIRST_TICK_MS).
    startup_seconds = 60

    def __init__(
        self,
        api_key: str,
        storage: ObjectStorage,
        *,
        bucket: str = "tryon",
        model: IkawnModel = "mirror-1",
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
        retry_delay: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model_id = f"ikawn:{model}"
        self._model = model
        self._storage = storage
        self._bucket = bucket
        self._retry_delay = retry_delay
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def create_session(
        self, reference_image: bytes, max_seconds: int, *, prompt: str = ""
    ) -> ProviderSession:
        local_id = str(uuid4())  # also the Idempotency-Key: one connection per our session
        image_url = await self._store(local_id, reference_image, max_seconds + IMAGE_URL_GRACE)
        session = await self._create(local_id)
        return ProviderSession(
            ref=session["id"],
            client={
                "provider": "ikawn",
                "model": self._model,
                "token": session["session_token"],
                "expires_at": None,
                "image_url": image_url,
                # No prompt of ours: iKawn's docs say to leave it blank with one garment
                # picture. A custom prompt replaces their default, which is the one that keeps
                # the person's face, hair, body, pose and background (ADR 0033 item 15).
                "prompt": "",
                # The SDK's sessionProvider must return iKawn's answer unchanged.
                "session": session,
            },
        )

    async def _store(self, local_id: str, image: bytes, ttl: int) -> str:
        content_type = sniff_content_type(image)
        key = f"webcam/{local_id}.{EXTENSIONS[content_type]}"
        await self._storage.put(self._bucket, key, image, content_type)
        return await self._storage.signed_url(self._bucket, key, ttl)

    async def _create(self, idempotency_key: str) -> dict[str, Any]:
        # No queue: a shopper waits for nothing behind another one (one stream per account).
        body = {"capability": "tryon", "queue": False, "model": self._model}
        headers = {"Idempotency-Key": idempotency_key}
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = await self._client.post("/sessions", json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise AppError(ERROR, f"iKawn unreachable: {type(exc).__name__}") from exc
            if response.status_code in RETRY_STATUSES and attempt < ATTEMPTS:
                await asyncio.sleep(self._retry_delay * attempt)
                continue
            break
        if response.status_code == 402:
            raise AppError(ERROR, "iKawn refused the session: not enough credits")
        if response.status_code == 429:
            raise AppError(ERROR, "iKawn refused the session: too many sessions")
        if response.is_error:
            raise AppError(ERROR, f"iKawn answered {response.status_code} to the session request")
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise TypeError("not an object")
            if not isinstance(data["id"], str) or not isinstance(data["session_token"], str):
                raise TypeError("id or session_token is not a string")
        except (ValueError, KeyError, TypeError) as exc:
            raise AppError(ERROR, "iKawn's session answer has no id or session_token") from exc
        return data

    async def stop_session(self, ref: str) -> None:
        try:
            response = await self._client.post(f"/sessions/{ref}/end", json={})
        except httpx.HTTPError as exc:
            raise AppError(ERROR, f"iKawn unreachable: {type(exc).__name__}") from exc
        if response.status_code in (404, 409):
            # Gone or already ending: nothing to stop (the contract asks for no error).
            logger.debug("iKawn session %s: end answered %s", ref, response.status_code)
            return
        if response.is_error:
            raise AppError(ERROR, f"iKawn answered {response.status_code} to the end request")

    async def used_seconds(self, ref: str) -> int | None:
        try:
            response = await self._client.get(f"/sessions/{ref}")
        except httpx.HTTPError as exc:
            raise AppError(ERROR, f"iKawn unreachable: {type(exc).__name__}") from exc
        if response.is_error:
            raise AppError(ERROR, f"iKawn answered {response.status_code} to the session read")
        try:
            data = response.json()
        except ValueError as exc:
            raise AppError(ERROR, "iKawn's session read is not JSON") from exc
        seconds = usage_seconds(data)
        if seconds is None:
            logger.info("iKawn session %s: no usage field, the browser's figure is charged", ref)
        return seconds


def usage_seconds(data: object) -> int | None:
    """Billed seconds of one session, rounded up (iKawn bills a partial second); None when the
    answer carries no usage figure."""
    if not isinstance(data, dict):
        return None
    for source in (data, data.get("usage")):
        if not isinstance(source, dict):
            continue
        for field in SECONDS_FIELDS:
            value = _number(source.get(field))
            if value is not None:
                return _seconds(value)
        credits = _number(source.get("charged_credits"))
        rate = _number(source.get("credits_per_second"))
        if credits is not None and rate:
            return _seconds(credits / rate)
    return None


def _seconds(value: float) -> int:
    # iKawn gives seconds with three decimals; round first so 20.0000001 stays 20.
    return math.ceil(round(value, 3))


def _number(value: object) -> float | None:
    # iKawn writes its figures as decimal strings ("usage_seconds": "12.345", seen 2026-12-10).
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None
