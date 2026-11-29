"""TF-08: MinioStorage against the Compose / CI MinIO."""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from ai_service.adapters.object_storage import MinioStorage
from ai_service.core.errors import AppError

pytestmark = pytest.mark.integration

ENDPOINT = os.environ.get("TEST_MINIO_ENDPOINT", "127.0.0.1:9000")
ACCESS_KEY = os.environ.get("TEST_MINIO_ACCESS_KEY", "mirra_minio")
SECRET_KEY = os.environ.get("TEST_MINIO_SECRET_KEY", "mirra_minio_dev")
BUCKET = "tryon-test"


@pytest.fixture
def storage() -> MinioStorage:
    return MinioStorage(ENDPOINT, ACCESS_KEY, SECRET_KEY)


async def test_tf08_put_get_sign_delete(storage: MinioStorage) -> None:
    key = f"tests/{uuid.uuid4()}.bin"
    await storage.put(BUCKET, key, b"hello", "application/octet-stream")
    assert await storage.get(BUCKET, key) == b"hello"

    url = await storage.signed_url(BUCKET, key, 60)
    async with httpx.AsyncClient() as client:
        signed = await client.get(url)
        unsigned = await client.get(storage.public_url(BUCKET, key))
    assert signed.content == b"hello"
    assert unsigned.status_code == 403  # the bucket is private

    await storage.delete(BUCKET, key)
    await storage.delete(BUCKET, key)  # deleting twice is fine
    with pytest.raises(AppError) as exc:
        await storage.get(BUCKET, key)
    assert exc.value.code == "NOT_FOUND"


async def test_tf08_a_public_endpoint_is_used_in_urls() -> None:
    storage = MinioStorage(ENDPOINT, ACCESS_KEY, SECRET_KEY, public_endpoint="media.example:9000")
    assert storage.public_url("products", "a.webp") == "http://media.example:9000/products/a.webp"
    assert (await storage.signed_url("tryon", "k", 60)).startswith("http://media.example:9000/")
