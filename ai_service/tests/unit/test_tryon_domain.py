"""JB-01: TryOnQuotaPolicy, OutfitComposer, result media checks and the image fetcher."""

from __future__ import annotations

import httpx
import pytest

from ai_service.adapters.image_fetcher import MAX_GARMENT_BYTES, HttpImageFetcher
from ai_service.composition import create_image_fetcher
from ai_service.core.errors import AppError
from ai_service.domain.tryon import (
    JobKind,
    OutfitComposer,
    QuotaExceeded,
    QuotaLimits,
    TryOnQuotaPolicy,
)
from ai_service.services.tryon_results import media_type
from tests.conftest import build_settings
from tests.images import opened, picture

LIMITS = QuotaLimits(image=5, video=2)


@pytest.mark.parametrize(
    ("kind", "used", "left"),
    [
        (JobKind.IMAGE, 0, 5),
        (JobKind.SET_IMAGE, 4, 1),
        (JobKind.IMAGE, 5, 0),
        (JobKind.IMAGE, 9, 0),
        (JobKind.VIDEO, 1, 1),
    ],
)
def test_jb01_remaining(kind: JobKind, used: int, left: int) -> None:
    assert TryOnQuotaPolicy().remaining(used, kind, LIMITS) == left


def test_jb01_f3_the_sixth_image_is_refused() -> None:
    TryOnQuotaPolicy().ensure_available(4, JobKind.IMAGE, LIMITS)
    with pytest.raises(QuotaExceeded):
        TryOnQuotaPolicy().ensure_available(5, JobKind.IMAGE, LIMITS)
    with pytest.raises(QuotaExceeded):
        TryOnQuotaPolicy().ensure_available(0, JobKind.IMAGE, QuotaLimits(image=0, video=0))


def test_jb01_composer_stacks_top_above_bottom_at_one_width() -> None:
    top = picture("PNG", size=(200, 100), color=(255, 0, 0))
    bottom = picture("PNG", size=(100, 100), color=(0, 0, 255))
    sheet = opened(OutfitComposer().compose(top, bottom)).convert("RGB")
    assert sheet.size == (100, 150)  # both 100 wide: 50 + 100 high
    upper, lower = sheet.getpixel((50, 20)), sheet.getpixel((50, 120))
    assert upper[0] > 200 > upper[2] and lower[2] > 200 > lower[0]


@pytest.mark.parametrize(
    ("kind", "data", "expected"),
    [
        (JobKind.IMAGE, picture("JPEG"), ("image/jpeg", "jpg")),
        (JobKind.SET_IMAGE, picture("PNG"), ("image/png", "png")),
        (JobKind.IMAGE, b"<html>error</html>", None),
        (JobKind.IMAGE, b"", None),
        (JobKind.IMAGE, None, None),
        (JobKind.VIDEO, b"\x00\x00\x00\x18ftypmp42...", ("video/mp4", "mp4")),
        (JobKind.VIDEO, picture(), None),
    ],
)
def test_jb01_result_files_are_checked(kind, data, expected) -> None:
    assert media_type(kind, data) == expected


def fetcher(handler) -> HttpImageFetcher:
    return HttpImageFetcher(transport=httpx.MockTransport(handler))


async def test_fetcher_returns_the_bytes() -> None:
    client = fetcher(lambda _: httpx.Response(200, content=b"img"))
    assert await client.fetch("http://media/x.webp") == b"img"


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(404), "NOT_FOUND"),
        (httpx.Response(503), "INTERNAL_ERROR"),
        (httpx.Response(200, content=b"x" * (MAX_GARMENT_BYTES + 1)), "FILE_TOO_LARGE"),
    ],
)
async def test_fetcher_errors(response: httpx.Response, code: str) -> None:
    with pytest.raises(AppError) as exc:
        await fetcher(lambda _: response).fetch("http://media/x.webp")
    assert exc.value.code == code


async def test_fetcher_reads_a_public_url_from_the_internal_host() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=b"img")

    client = HttpImageFetcher(
        transport=httpx.MockTransport(handler),
        rewrites={"http://127.0.0.1:9000/": "http://minio:9000/"},
    )
    assert await client.fetch("http://127.0.0.1:9000/products/a/kem-1.webp") == b"img"
    assert await client.fetch("https://cdn.example/b.webp") == b"img"
    assert seen == ["http://minio:9000/products/a/kem-1.webp", "https://cdn.example/b.webp"]


@pytest.mark.parametrize(
    ("public", "public_secure", "rewrites"),
    [
        ("127.0.0.1:9000", None, {"http://127.0.0.1:9000/": "http://minio:9000/"}),
        ("media.shop.vn", True, {"https://media.shop.vn/": "http://minio:9000/"}),
        ("", None, {}),
        ("minio:9000", None, {}),
    ],
)
def test_the_fetcher_rewrites_only_a_distinct_public_host(
    public: str, public_secure: bool | None, rewrites: dict[str, str]
) -> None:
    settings = build_settings(
        minio_endpoint="minio:9000",
        minio_secure=False,
        minio_public_endpoint=public,
        minio_public_secure=public_secure,
    )
    assert create_image_fetcher(settings)._rewrites == rewrites
