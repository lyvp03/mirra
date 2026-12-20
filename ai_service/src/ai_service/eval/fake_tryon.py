"""In-memory ObjectStorage, scripted PersonDetector, try-on provider and image fetcher."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Mapping

from PIL import Image

from ai_service.adapters.image_fetcher import ImageFetcher
from ai_service.adapters.image_moderation import ImageModerator, ModerationUnavailable
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import ProviderSession, RealtimeTryOnProvider
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.core.errors import AppError
from ai_service.domain.images import PersonBox
from ai_service.domain.tryon import ProviderResult, ProviderState

ONE_PERSON = PersonBox(0.3, 0.05, 0.4, 0.9, full_body=True)


class FakePersonDetector:
    def __init__(self, people: list[PersonBox] | None = None) -> None:
        self.people = [ONE_PERSON] if people is None else people
        self.seen: list[bytes] = []

    def detect(self, image: bytes) -> list[PersonBox]:
        self.seen.append(image)
        return list(self.people)


class InMemoryStorage(ObjectStorage):
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        self.objects[bucket, key] = (data, content_type)

    async def get(self, bucket: str, key: str) -> bytes:
        if (bucket, key) not in self.objects:
            raise AppError("NOT_FOUND", f"No object {bucket}/{key}")
        return self.objects[bucket, key][0]

    async def delete(self, bucket: str, key: str) -> None:
        self.objects.pop((bucket, key), None)

    def public_url(self, bucket: str, key: str) -> str:
        return f"memory://{bucket}/{key}"

    async def signed_url(self, bucket: str, key: str, ttl: int) -> str:
        return f"memory://{bucket}/{key}?ttl={ttl}"


SIGNATURE_HEADER = "x-fake-signature"
SIGNATURE = "fake-secret"


def placeholder(seed: str = "", size: tuple[int, int] = (120, 240)) -> bytes:
    """A flat colored JPEG standing in for a photo or a result."""
    red, green, blue = hashlib.sha256(seed.encode()).digest()[:3]
    out = io.BytesIO()
    Image.new("RGB", size, (red, green, blue)).save(out, format="JPEG")
    return out.getvalue()


class FakeTryOnProvider(TryOnProvider):
    """Accepts every job. `results` scripts what `fetch_result` answers per ref; any other ref
    answers `default_state` (COMPLETED with a placeholder picture)."""

    model_id = "fake:tryon"

    def __init__(
        self,
        *,
        supports_webhook: bool = False,
        default_state: ProviderState = ProviderState.COMPLETED,
    ) -> None:
        self.supports_webhook = supports_webhook
        self.default_state = default_state
        self.submitted: list[dict] = []
        self.results: dict[str, ProviderResult] = {}
        self.fail_submit: Exception | None = None
        self.fetched: list[str] = []

    async def submit_image(self, person: bytes, garment: bytes, callback_url: str) -> str:
        return self._accept("image", person=person, garment=garment, callback_url=callback_url)

    async def submit_video(self, image: bytes, callback_url: str) -> str:
        return self._accept("video", person=image, callback_url=callback_url)

    def _accept(self, kind: str, **inputs: object) -> str:
        if self.fail_submit is not None:
            raise self.fail_submit
        ref = f"fake-{kind}-{len(self.submitted) + 1}-{id(self):x}"
        self.submitted.append({"ref": ref, "kind": kind, **inputs})
        return ref

    def parse_callback(
        self, body: bytes, headers: Mapping[str, str], query: Mapping[str, str] | None = None
    ) -> ProviderResult:
        if headers.get(SIGNATURE_HEADER) != SIGNATURE:
            raise AppError("INVALID_SIGNATURE", "Bad callback signature")
        data = json.loads(body)
        state = ProviderState(data["state"])
        media = self._media(data["ref"]) if state is ProviderState.COMPLETED else None
        return ProviderResult(data["ref"], state, media, data.get("error", ""))

    async def fetch_result(self, ref: str) -> ProviderResult:
        self.fetched.append(ref)
        if ref in self.results:
            return self.results[ref]
        media = self._media(ref) if self.default_state is ProviderState.COMPLETED else None
        return ProviderResult(ref, self.default_state, media)

    def _media(self, ref: str) -> bytes:
        if "video" in ref:
            return b"\x00\x00\x00\x18ftypmp42fake video"
        return placeholder(ref)


class FakeImageFetcher(ImageFetcher):
    def __init__(self) -> None:
        self.fetched: list[str] = []
        self.missing: set[str] = set()

    async def fetch(self, url: str) -> bytes:
        self.fetched.append(url)
        if url in self.missing:
            raise AppError("NOT_FOUND", f"No image at {url}")
        return placeholder(url)


class FakeRealtimeProvider(RealtimeTryOnProvider):
    model_id = "fake:webcam"

    def __init__(self) -> None:
        self.created: list[dict] = []
        self.stopped: list[str] = []
        self.reported: int | None = None  # what `used_seconds` answers
        self.fail_create: Exception | None = None
        self.warmed = 0  # calls of `warm`

    async def create_session(
        self, reference_image: bytes, max_seconds: int, *, prompt: str = ""
    ) -> ProviderSession:
        if self.fail_create is not None:
            raise self.fail_create
        ref = f"rt-{len(self.created) + 1}-{id(self):x}"
        self.created.append(
            {"ref": ref, "image": reference_image, "max_seconds": max_seconds, "prompt": prompt}
        )
        # What the browser gets (plan c10 section 6, ADR 0029): the same keys as the Decart
        # adapter, so the web's fake client can tell the two apart by `provider`.
        client = {
            "provider": "fake",
            "model": "fake",
            "token": f"token-{ref}",
            "prompt": prompt,
            "image_url": None,
        }
        return ProviderSession(ref, client)

    async def warm(self) -> None:
        self.warmed += 1

    async def stop_session(self, ref: str) -> None:
        self.stopped.append(ref)

    async def used_seconds(self, ref: str) -> int | None:
        return self.reported


class FakeImageModerator(ImageModerator):
    def __init__(self) -> None:
        self.found: list[str] = []  # categories it reports
        self.unavailable = False
        self.seen: list[bytes] = []

    async def sensitive_categories(self, jpeg: bytes) -> list[str]:
        self.seen.append(jpeg)
        if self.unavailable:
            raise ModerationUnavailable("down")
        return list(self.found)
