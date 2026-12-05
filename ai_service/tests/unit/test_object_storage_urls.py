"""Browser URLs of MinioStorage: MINIO_PUBLIC_SECURE as in core (plan C11 section 2). Building
and presigning URLs needs no MinIO: the region is given, so nothing is requested."""

from __future__ import annotations

from ai_service.adapters.object_storage import MinioStorage
from ai_service.composition import create_storage
from tests.conftest import build_settings


def storage(**kwargs) -> MinioStorage:
    return MinioStorage("minio:9000", "ai", "secret", **kwargs)


async def test_without_public_secure_urls_follow_minio_secure() -> None:
    plain, tls = storage(public_endpoint="media.example"), storage(secure=True)

    assert plain.public_url("products", "a.webp") == "http://media.example/products/a.webp"
    assert (await plain.signed_url("tryon", "k.webp", 60)).startswith("http://media.example/")
    assert tls.public_url("products", "a.webp") == "https://minio:9000/products/a.webp"
    assert (await tls.signed_url("tryon", "k.webp", 60)).startswith("https://minio:9000/")


async def test_the_public_address_may_be_the_only_secure_one() -> None:
    s = storage(public_endpoint="media.example", public_secure=True)

    assert s.public_url("products", "a.webp") == "https://media.example/products/a.webp"
    url = await s.signed_url("tryon", "results/k.webp", 900)
    assert url.startswith("https://media.example/tryon/results/k.webp?")
    assert "X-Amz-Signature=" in url
    assert not s._client._base_url.is_https  # uploads stay on the internal network


async def test_public_secure_false_overrides_minio_secure() -> None:
    s = storage(secure=True, public_endpoint="127.0.0.1:9000", public_secure=False)

    assert (await s.signed_url("tryon", "k", 60)).startswith("http://127.0.0.1:9000/tryon/k?")


async def test_the_setting_reaches_the_storage() -> None:
    settings = build_settings(
        minio_access_key="ai",
        minio_secret_key="secret",
        minio_endpoint="minio:9000",
        minio_public_endpoint="media.example",
        minio_public_secure=True,
    )

    s = create_storage(settings)

    assert s is not None
    assert (await s.signed_url("tryon", "k", 60)).startswith("https://media.example/tryon/k?")


def test_an_empty_variable_means_as_minio_secure(monkeypatch) -> None:
    monkeypatch.setenv("MINIO_PUBLIC_SECURE", "")

    assert build_settings().minio_public_secure is None
