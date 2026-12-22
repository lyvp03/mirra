"""OpenAITryOnProvider (B6 4-2, ADR 0041): photo try-on with OpenAI's image edit API.

One `POST /v1/images/edits` call with the customer's photo and the garment picture returns the
finished picture, so the provider is synchronous: `submit_image` waits for it (10-60 s), keeps it
in memory under a reference of our own, and the runner reads it back at once through
`fetch_result`. There is no webhook and no video. The output size follows the photo's aspect
ratio, so the model never reframes the customer. A picture the API's output check blocks
(`moderation_blocked`, seen on sheer lace in the trial of 2026-12-22) is asked for once more.
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import secrets
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal

import httpx
from PIL import Image, ImageOps

from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.tryon import ProviderResult, ProviderState

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-image-2.5-sunburst"
DEFAULT_BASE_URL = "https://api.openai.com/v1"
LONG_EDGE = 1536  # pixels of the output's long edge
SIZE_STEP = 16  # the API wants both edges in multiples of 16
MAX_ASPECT = 3.0  # the API's widest ratio; a longer photo is cropped to it
KEEP_SECONDS = 30 * 60  # a result not read back by then is dropped (the job timeout is 10 min)
BLOCKED = "moderation_blocked"
Quality = Literal["low", "medium", "high"]

# The prompt sits with the others (ai_service/CLAUDE.md); read as a file, not imported.
PROMPT_FILE = Path(__file__).resolve().parents[1] / "agent" / "prompts" / "tryon_openai.md"


class OpenAITryOnProvider(TryOnProvider):
    supports_webhook = False
    supports_video = False
    synchronous = True

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        quality: Quality = "medium",
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not api_key:
            raise ValueError("OpenAITryOnProvider needs an API key")
        self.model_id = f"openai:{model}"
        self._model = model
        self._quality = quality
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {api_key}"},
        )
        self._clock = clock
        self._done: dict[str, tuple[float, ProviderResult]] = {}
        self._prompt = PROMPT_FILE.read_text(encoding="utf-8").strip()

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ submit

    async def submit_image(self, person: bytes, garment: bytes, callback_url: str) -> str:
        photo, size = await asyncio.to_thread(fit_photo, person)
        body = {
            "model": self._model,
            "images": [{"image_url": photo}, {"image_url": await asyncio.to_thread(png, garment)}],
            "prompt": self._prompt,
            "size": size,
            "quality": self._quality,
            "output_format": "jpeg",
            "output_compression": 90,
        }
        try:
            data = await self._edit(body)
        except _Blocked:
            logger.warning("OpenAI's output check blocked a try-on picture; asking once more")
            try:
                data = await self._edit(body)
            except _Blocked as exc:
                raise AppError("INTERNAL_ERROR", "OpenAI blocked the try-on picture twice") from exc
        media = _picture(data)
        ref = f"openai-{secrets.token_hex(12)}"
        self._keep(ref, ProviderResult(ref, ProviderState.COMPLETED, media=media))
        return ref

    async def submit_video(self, image: bytes, callback_url: str) -> str:
        raise AppError("FEATURE_DISABLED", "The OpenAI try-on makes no videos")

    # ------------------------------------------------------------------ results

    def parse_callback(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> ProviderResult:
        raise AppError("INVALID_SIGNATURE", "The OpenAI try-on sends no callbacks")

    async def fetch_result(self, ref: str) -> ProviderResult:
        self._drop_old()
        kept = self._done.get(ref)
        if kept is None:
            # Kept in this process only: after a restart the picture is gone and the job fails
            # (the customer keeps the use) instead of waiting for the 10-minute timeout.
            return ProviderResult(ref, ProviderState.FAILED, error="result not kept any more")
        return kept[1]

    def _keep(self, ref: str, result: ProviderResult) -> None:
        self._drop_old()
        self._done[ref] = (self._clock() + KEEP_SECONDS, result)

    def _drop_old(self) -> None:
        now = self._clock()
        for ref in [r for r, (until, _) in self._done.items() if until <= now]:
            del self._done[ref]

    # ------------------------------------------------------------------ http

    async def _edit(self, body: dict[str, Any]) -> Any:
        try:
            response = await self._client.post(f"{self._base_url}/images/edits", json=body)
        except httpx.HTTPError as exc:
            raise AppError("INTERNAL_ERROR", f"OpenAI unreachable: {type(exc).__name__}") from exc
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.is_error:
            error = data.get("error") if isinstance(data, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            if code == BLOCKED:
                raise _Blocked
            message = error.get("message") if isinstance(error, dict) else response.text[:200]
            raise AppError("INTERNAL_ERROR", f"OpenAI answered {response.status_code}: {message}")
        return data


class _Blocked(Exception):
    """The API's own check refused the picture it drew."""


def _picture(data: Any) -> bytes:
    try:
        return base64.b64decode(data["data"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise AppError("INTERNAL_ERROR", "OpenAI answered without a picture") from exc


def output_size(width: int, height: int) -> tuple[int, int]:
    """The output size with the photo's aspect ratio (at most 3:1): long edge 1536, both edges
    multiples of 16."""
    aspect = min(max(width / height, 1 / MAX_ASPECT), MAX_ASPECT)
    if aspect >= 1:
        return LONG_EDGE, _step(LONG_EDGE / aspect)
    return _step(LONG_EDGE * aspect), LONG_EDGE


def _step(value: float) -> int:
    return max(SIZE_STEP, round(value / SIZE_STEP) * SIZE_STEP)


def fit_photo(data: bytes) -> tuple[str, str]:
    """The customer's photo upright, centre-cropped to the output's exact ratio (a few pixels at
    most, more only past 3:1) and scaled to it, as a PNG data URI; and the size to ask for."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, ValueError) as exc:
        raise AppError("VALIDATION_ERROR", "The customer's photo cannot be read") from exc
    width, height = output_size(*image.size)
    image = ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS)
    return _data_uri(image), f"{width}x{height}"


def png(data: bytes) -> str:
    """Any garment picture (WebP, PNG, JPEG) as a PNG data URI."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            image = opened.convert("RGBA" if opened.mode in ("RGBA", "LA", "P") else "RGB")
    except (OSError, ValueError) as exc:
        raise AppError("VALIDATION_ERROR", "The garment picture cannot be read") from exc
    return _data_uri(image)


def _data_uri(image: Image.Image) -> str:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
