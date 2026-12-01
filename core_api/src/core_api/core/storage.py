"""ObjectStorage (B6 2) on MinIO. Bucket `products` is read by anyone; others stay private and
are read through signed URLs (B5 1-2). The MinIO client is synchronous, so calls run in a thread.
"""

from __future__ import annotations

import asyncio
import io
import json
from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import timedelta
from urllib.parse import quote

from minio import Minio
from minio.error import S3Error

REGION = "us-east-1"  # MinIO's default; given so presigning needs no lookup request


class ObjectStorage(ABC):
    @abstractmethod
    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    async def delete(self, bucket: str, key: str) -> None:
        """No error when the object is already gone."""

    @abstractmethod
    def public_url(self, bucket: str, key: str) -> str: ...

    @abstractmethod
    async def signed_url(self, bucket: str, key: str, ttl: int) -> str:
        """A temporary download URL, valid for `ttl` seconds."""


class MinioStorage(ObjectStorage):
    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        *,
        secure: bool = False,
        public_endpoint: str = "",
        public_secure: bool | None = None,
        public_buckets: Iterable[str] = (),
    ) -> None:
        """`public_endpoint`: the host browsers reach MinIO at, when it differs (B3 5-1); it
        may use HTTPS (`public_secure`) while uploads stay on the internal network."""
        browsers_secure = secure if public_secure is None else public_secure

        def client(host: str, tls: bool) -> Minio:
            return Minio(
                host, access_key=access_key, secret_key=secret_key, secure=tls, region=REGION
            )

        self.uses_tls = secure  # between this service and the store
        self._client = client(endpoint, secure)
        self._public = client(public_endpoint or endpoint, browsers_secure)
        scheme = "https" if browsers_secure else "http"
        self._public_base = f"{scheme}://{public_endpoint or endpoint}"
        self._public_buckets = frozenset(public_buckets)
        self._ready: set[str] = set()

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        def upload() -> None:
            self._prepare(bucket)
            self._client.put_object(
                bucket, key, io.BytesIO(data), len(data), content_type=content_type
            )

        await asyncio.to_thread(upload)

    async def delete(self, bucket: str, key: str) -> None:
        try:
            await asyncio.to_thread(self._client.remove_object, bucket, key)
        except S3Error as exc:
            if exc.code != "NoSuchBucket":
                raise

    def public_url(self, bucket: str, key: str) -> str:
        return f"{self._public_base}/{bucket}/{quote(key)}"

    async def signed_url(self, bucket: str, key: str, ttl: int) -> str:
        return await asyncio.to_thread(
            self._public.presigned_get_object, bucket, key, timedelta(seconds=ttl)
        )

    def drop_bucket(self, bucket: str) -> None:
        """Remove a bucket with everything in it (tests)."""
        if self._client.bucket_exists(bucket):
            for item in self._client.list_objects(bucket, recursive=True):
                self._client.remove_object(bucket, item.object_name)
            self._client.remove_bucket(bucket)
        self._ready.discard(bucket)

    def _prepare(self, bucket: str) -> None:
        """Create the bucket; a public one also gets anonymous reading, even if someone else
        created it."""
        if bucket in self._ready:
            return
        if not self._client.bucket_exists(bucket):
            self._client.make_bucket(bucket)
        if bucket in self._public_buckets:
            self._client.set_bucket_policy(bucket, _read_only_policy(bucket))
        self._ready.add(bucket)


def _read_only_policy(bucket: str) -> str:
    """Anyone may fetch an object whose key they know; listing and writing stay closed."""
    statement = {
        "Effect": "Allow",
        "Principal": {"AWS": ["*"]},
        "Action": ["s3:GetObject"],
        "Resource": [f"arn:aws:s3:::{bucket}/*"],
    }
    return json.dumps({"Version": "2012-10-17", "Statement": [statement]})
