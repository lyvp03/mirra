"""CAT-05: MinioStorage against the real object store (docker compose up -d)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from tests.conftest import build_settings

from core_api.composition import create_storage
from core_api.core.storage import MinioStorage

pytestmark = pytest.mark.integration


@pytest.fixture
async def buckets() -> AsyncIterator[tuple[MinioStorage, str, str]]:
    """(storage, a public bucket, a private one), emptied and removed afterwards."""
    suffix = uuid.uuid4().hex[:10]
    public, private = f"test-public-{suffix}", f"test-private-{suffix}"
    storage = create_storage(build_settings(), public_buckets={public})
    try:
        yield storage, public, private
    finally:
        for bucket in (public, private):
            storage.drop_bucket(bucket)


async def fetch(url: str) -> httpx.Response:
    async with httpx.AsyncClient() as client:
        return await client.get(url)


async def test_cat05_anyone_reads_a_public_bucket(buckets) -> None:
    storage, public, _ = buckets

    await storage.put(public, "fleur-top/kem 1.webp", b"photo", "image/webp")
    response = await fetch(storage.public_url(public, "fleur-top/kem 1.webp"))

    assert (response.status_code, response.content) == (200, b"photo")
    assert response.headers["content-type"] == "image/webp"


async def test_cat05_nobody_lists_or_writes_a_public_bucket(buckets) -> None:
    storage, public, _ = buckets
    await storage.put(public, "a.webp", b"photo", "image/webp")
    root = storage.public_url(public, "").rstrip("/")

    async with httpx.AsyncClient() as client:
        listing = await client.get(root)
        written = await client.put(f"{root}/b.webp", content=b"x")
        removed = await client.delete(f"{root}/a.webp")

    assert [listing.status_code, written.status_code, removed.status_code] == [403, 403, 403]


async def test_cat05_a_private_bucket_needs_a_signed_url(buckets) -> None:
    storage, _, private = buckets
    await storage.put(private, "a.webp", b"photo", "image/webp")

    anonymous = await fetch(storage.public_url(private, "a.webp"))
    signed = await fetch(await storage.signed_url(private, "a.webp", ttl=60))

    assert anonymous.status_code == 403
    assert (signed.status_code, signed.content) == (200, b"photo")


async def test_cat05_a_deleted_object_is_gone_and_deleting_again_is_fine(buckets) -> None:
    storage, public, _ = buckets
    await storage.put(public, "a.webp", b"photo", "image/webp")

    await storage.delete(public, "a.webp")
    await storage.delete(public, "a.webp")
    await storage.delete("test-never-created", "a.webp")

    assert (await fetch(storage.public_url(public, "a.webp"))).status_code == 404


def test_cat05_browsers_may_use_another_address() -> None:
    settings = build_settings(
        minio_endpoint="minio:9000", minio_public_endpoint="media.example", minio_secure=True
    )

    url = create_storage(settings).public_url("products", "a/b.webp")

    assert url == "https://media.example/products/a/b.webp"


def test_cat05_the_public_address_may_be_the_only_secure_one() -> None:
    settings = build_settings(
        minio_endpoint="minio:9000",
        minio_public_endpoint="media.example",
        minio_public_secure=True,
    )

    storage = create_storage(settings)

    assert storage.public_url("products", "a.webp") == "https://media.example/products/a.webp"
    assert not storage.uses_tls  # uploads stay inside the network
