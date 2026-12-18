"""FashnTryOnProvider (B6 4-2, roadmap track P, ADR 0023): FASHN `tryon-v1.6` and its
image-to-video model, both behind `POST /v1/run` + `GET /v1/status/{id}`.

FASHN posts the status object to `webhook_url` but does not sign it, so B5 2-5's
`INVALID_SIGNATURE` is kept by a secret of our own in the callback URL: `?nonce=<random>&sig=
HMAC-SHA256(secret, nonce)`. A result is a CDN URL (kept 3 days) that `resolve` downloads, or a
data URI when FASHN inlines it. Docs read 2026-12-03: docs.fashn.ai/api-reference/tryon-v1-6,
/api-reference/image-to-video, /api-overview/webhooks.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.images import sniff_content_type
from ai_service.domain.tryon import ProviderResult, ProviderState

logger = logging.getLogger(__name__)

IMAGE_MODEL = "tryon-v1.6"
VIDEO_MODEL = "image-to-video"
VIDEO_DURATION = 5  # seconds; 480p x 5 s = 1 credit, the cheapest video (plan 4)
VIDEO_RESOLUTION = "480p"
DEFAULT_BASE_URL = "https://api.fashn.ai/v1"
MAX_RESULT_BYTES = 30 * 1024 * 1024  # FASHN's own input ceiling; a result is smaller
PENDING_STATUSES = frozenset({"starting", "in_queue", "processing"})
Mode = Literal["performance", "balanced", "quality"]


class FashnTryOnProvider(TryOnProvider):
    model_id = f"fashn:{IMAGE_MODEL}"
    supports_webhook = True

    def __init__(
        self,
        api_key: str,
        webhook_secret: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        mode: Mode = "balanced",
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not webhook_secret:
            raise ValueError("FashnTryOnProvider needs a webhook secret")
        self._secret = webhook_secret.encode()
        self._mode = mode
        self._base_url = base_url.rstrip("/")
        # No default Authorization header: result files are fetched from a CDN, which must
        # never see the key.
        self._auth = {"Authorization": f"Bearer {api_key}"}
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ submit

    async def submit_image(self, person: bytes, garment: bytes, callback_url: str) -> str:
        inputs = {
            "model_image": data_uri(person),
            "garment_image": data_uri(garment),
            "category": "auto",  # a full outfit swap for a set sheet (plan 4)
            # A garment-only picture where the catalogue has one, else an on-model photo (ADR
            # 0003); "model" would fail on the former, which has no body pose.
            "garment_photo_type": "auto",
            "mode": self._mode,
            "num_samples": 1,
            "output_format": "jpeg",
        }
        return await self._run(IMAGE_MODEL, inputs, callback_url)

    async def submit_video(self, image: bytes, callback_url: str) -> str:
        inputs = {
            "image": data_uri(image),
            "duration": VIDEO_DURATION,
            "resolution": VIDEO_RESOLUTION,
        }
        return await self._run(VIDEO_MODEL, inputs, callback_url)

    async def _run(self, model_name: str, inputs: dict[str, Any], callback_url: str) -> str:
        response = await self._api(
            "POST",
            "/run",
            params={"webhook_url": self.signed_callback_url(callback_url)},
            json={"model_name": model_name, "inputs": inputs},
        )
        data = _json(response)
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise AppError("INTERNAL_ERROR", "FASHN accepted the run without an id")
        return data["id"]

    def signed_callback_url(self, callback_url: str) -> str:
        nonce = secrets.token_hex(16)
        query = urlencode({"nonce": nonce, "sig": self._signature(nonce)})
        return f"{callback_url}{'&' if '?' in callback_url else '?'}{query}"

    def _signature(self, nonce: str) -> str:
        return hmac.new(self._secret, nonce.encode(), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------------ results

    def parse_callback(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> ProviderResult:
        query = query or {}
        nonce, sig = query.get("nonce", ""), query.get("sig", "")
        if not (nonce and sig and hmac.compare_digest(sig, self._signature(nonce))):
            raise AppError("INVALID_SIGNATURE", "The callback URL secret is missing or wrong")
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", "The callback body is not JSON") from exc
        return self.parse_status(data)

    async def fetch_result(self, ref: str) -> ProviderResult:
        response = await self._api("GET", f"/status/{ref}")
        return await self.resolve(self.parse_status(_json(response)))

    def parse_status(self, data: Any) -> ProviderResult:
        """FASHN's status object (`id`, `status`, `output`, `error`) as a ProviderResult."""
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            raise AppError("VALIDATION_ERROR", "Not a FASHN status object")
        ref, status = data["id"], data.get("status")
        if status == "completed":
            output = data.get("output") or []
            first = output[0] if isinstance(output, list) and output else None
            if not isinstance(first, str):
                return ProviderResult(ref, ProviderState.FAILED, error="completed without output")
            if first.startswith("data:"):
                return ProviderResult(ref, ProviderState.COMPLETED, media=decode_data_uri(first))
            return ProviderResult(ref, ProviderState.COMPLETED, media_url=first)
        if status == "failed":
            return ProviderResult(ref, ProviderState.FAILED, error=_error_text(data.get("error")))
        if status not in PENDING_STATUSES:
            # An unknown state is left open: the sweeper asks again and times out at worst.
            logger.warning("FASHN job %s has an unknown status %r", ref, status)
        return ProviderResult(ref, ProviderState.PENDING)

    async def resolve(self, result: ProviderResult) -> ProviderResult:
        if result.media is not None or not result.media_url:
            return result
        # The URL comes from a callback body: only a public https address is ever fetched.
        if not result.media_url.startswith("https://"):
            raise AppError("VALIDATION_ERROR", "FASHN's result URL is not https")
        try:
            async with self._client.stream("GET", result.media_url) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_RESULT_BYTES:
                        raise AppError("FILE_TOO_LARGE", "FASHN's result file is too large")
        except httpx.HTTPError as exc:
            raise AppError(
                "INTERNAL_ERROR", f"Cannot download the FASHN result: {type(exc).__name__}"
            ) from exc
        return replace(result, media=bytes(data))

    # ------------------------------------------------------------------ http

    async def _api(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await self._client.request(
                method, f"{self._base_url}{path}", headers=self._auth, **kwargs
            )
        except httpx.HTTPError as exc:
            raise AppError("INTERNAL_ERROR", f"FASHN unreachable: {type(exc).__name__}") from exc
        if response.is_error:
            raise AppError(
                "INTERNAL_ERROR", f"FASHN answered {response.status_code}: {_body_error(response)}"
            )
        return response


def data_uri(image: bytes) -> str:
    return f"data:{sniff_content_type(image)};base64,{base64.b64encode(image).decode()}"


def decode_data_uri(uri: str) -> bytes:
    header, _, payload = uri.partition(",")
    if not header.endswith(";base64") or not payload:
        raise AppError("VALIDATION_ERROR", "FASHN's inline result is not base64")
    try:
        return base64.b64decode(payload, validate=True)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", "FASHN's inline result is not base64") from exc


def _error_text(error: Any) -> str:
    """FASHN's `error` is an object (`name`, `message`) or, in older answers, a string."""
    if isinstance(error, dict):
        return str(error.get("message") or error.get("name") or "failed")
    return str(error or "failed")


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise AppError("INTERNAL_ERROR", "FASHN did not answer with JSON") from exc


def _body_error(response: httpx.Response) -> str:
    try:
        return _error_text(response.json().get("error"))
    except (ValueError, AttributeError):
        return response.text[:200]
