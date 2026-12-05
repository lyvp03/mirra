"""DecartRealtimeProvider (B6 4-3, roadmap track P, ADR 0023): Decart's `lucy-vton-3.6`.

The browser connects to Decart itself with the SDK `@decartai/sdk` and a short-lived client
token (`ek_...`), then calls `set({prompt, image})` with the garment picture: so the server stores
the reference image behind a presigned URL and mints the token with the permanent key
(`dct_...`). Decart has no call to stop a session and no per-session usage figure; the
`maxSessionDuration` constraint of the token is the server-side cut-off (B1 6-1).
Docs read 2026-12-03: docs.platform.decart.ai (client-tokens, models/realtime/virtual-try-on).
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

import httpx

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import ProviderSession, RealtimeTryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.images import EXTENSIONS, sniff_content_type

logger = logging.getLogger(__name__)

MODEL = "lucy-vton-3.6"
DEFAULT_BASE_URL = "https://api.decart.ai"
# The path `client.tokens.create` of @decartai/sdk 0.2.14 posts to (dist/tokens/client.js).
# Body and answer fields match (expiresIn, allowedModels, allowedOrigins, constraints, metadata
# → apiKey, expiresAt). Still configurable (DECART_TOKENS_PATH) should a later SDK move it.
TOKENS_PATH = "/v1/client/tokens"
MIN_SESSION_SECONDS = 10  # Decart's minimum for `maxSessionDuration`
IMAGE_URL_GRACE = 120  # the presigned garment URL outlives the session by this much
ERROR = "REALTIME_PROVIDER_ERROR"


class DecartRealtimeProvider(RealtimeTryOnProvider):
    model_id = f"decart:{MODEL}"

    def __init__(
        self,
        api_key: str,
        storage: ObjectStorage,
        *,
        web_origin: str,
        bucket: str = "tryon",
        base_url: str = DEFAULT_BASE_URL,
        token_seconds: int = 120,
        tokens_path: str = TOKENS_PATH,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._storage = storage
        self._web_origin = web_origin
        self._bucket = bucket
        self._token_seconds = token_seconds
        self._tokens_path = tokens_path
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"x-api-key": api_key},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def create_session(
        self, reference_image: bytes, max_seconds: int, *, prompt: str = ""
    ) -> ProviderSession:
        session_id = str(uuid4())
        image_url = await self._store(session_id, reference_image, max_seconds + IMAGE_URL_GRACE)
        token = await self._mint_token(session_id, max(max_seconds, MIN_SESSION_SECONDS))
        return ProviderSession(
            ref=session_id,
            client={
                "provider": "decart",
                "model": MODEL,
                "token": token["apiKey"],
                "expires_at": token.get("expiresAt"),
                "image_url": image_url,
                "prompt": prompt,
            },
        )

    async def _store(self, session_id: str, image: bytes, ttl: int) -> str:
        content_type = sniff_content_type(image)
        key = f"webcam/{session_id}.{EXTENSIONS[content_type]}"
        await self._storage.put(self._bucket, key, image, content_type)
        return await self._storage.signed_url(self._bucket, key, ttl)

    async def _mint_token(self, session_id: str, max_session_seconds: int) -> dict[str, Any]:
        body = {
            "expiresIn": self._token_seconds,
            "allowedModels": [MODEL],
            "allowedOrigins": [self._web_origin],
            "constraints": {"realtime": {"maxSessionDuration": max_session_seconds}},
            "metadata": {"session": session_id},
        }
        try:
            response = await self._client.post(self._tokens_path, json=body)
        except httpx.HTTPError as exc:
            raise AppError(ERROR, f"Decart unreachable: {type(exc).__name__}") from exc
        if response.status_code == 429:
            # Plan 3.5: Decart's concurrency limit is not documented; the budget keeps it low.
            raise AppError(ERROR, "Decart refused the token: too many sessions")
        if response.is_error:
            raise AppError(ERROR, f"Decart answered {response.status_code} to the token request")
        try:
            data = response.json()
            if not isinstance(data, dict) or not isinstance(data["apiKey"], str):
                raise TypeError("apiKey is not a string")
        except (ValueError, KeyError, TypeError) as exc:
            raise AppError(ERROR, "Decart's token answer has no apiKey") from exc
        return data

    async def stop_session(self, ref: str) -> None:
        # No such call at Decart: the token's maxSessionDuration ends the session (ADR 0023).
        logger.debug("Decart session %s: nothing to stop, the token cap ends it", ref)

    async def used_seconds(self, ref: str) -> int | None:
        return None  # no per-session usage API; the browser's figure is charged
