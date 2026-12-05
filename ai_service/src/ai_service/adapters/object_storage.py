"""ObjectStorage (B6 2) on MinIO. Buckets: `tryon` private (signed URLs), `products` public.

`get` is an addition to B6's interface (docs/plans/tryon-foundations.md 2.4). The MinIO client
is synchronous, so calls run in a thread.
"""

from __future__ import annotations

import asyncio
import io
from abc import ABC, abstractmethod
from datetime import timedelta

from minio import Minio
from minio.error import S3Error

from ai_service.core.errors import AppError

REGION = "us-east-1"  # MinIO's default; given so presigning needs no lookup request


class ObjectStorage(ABC):
    @abstractmethod
    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    async def get(self, bucket: str, key: str) -> bytes:
        """AppError NOT_FOUND when there is no such object."""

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
    ) -> None:
        """`public_endpoint`: the host browsers reach MinIO at, when it differs (B3 5-1); it
        may use HTTPS (`public_secure`, None = as `secure`) while uploads stay on the internal
        network. Public and signed URLs both use it, as in core."""
        browsers_secure = secure if public_secure is None else public_secure

        def client(host: str, tls: bool) -> Minio:
            return Minio(
                host, access_key=access_key, secret_key=secret_key, secure=tls, region=REGION
            )

        self._client = client(endpoint, secure)
        self._public = client(public_endpoint or endpoint, browsers_secure)
        scheme = "https" if browsers_secure else "http"
        self._public_base = f"{scheme}://{public_endpoint or endpoint}"
        self._buckets: set[str] = set()

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        def upload() -> None:
            self._ensure(bucket)
            self._client.put_object(
                bucket, key, io.BytesIO(data), len(data), content_type=content_type
            )

        await asyncio.to_thread(upload)

    async def get(self, bucket: str, key: str) -> bytes:
        def download() -> bytes:
            response = self._client.get_object(bucket, key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()

        try:
            return await asyncio.to_thread(download)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                raise AppError("NOT_FOUND", f"No object {bucket}/{key}") from exc
            raise

    async def delete(self, bucket: str, key: str) -> None:
        try:
            await asyncio.to_thread(self._client.remove_object, bucket, key)
        except S3Error as exc:
            if exc.code != "NoSuchBucket":
                raise

    def public_url(self, bucket: str, key: str) -> str:
        return f"{self._public_base}/{bucket}/{key}"

    async def signed_url(self, bucket: str, key: str, ttl: int) -> str:
        return await asyncio.to_thread(
            self._public.presigned_get_object, bucket, key, timedelta(seconds=ttl)
        )

    def _ensure(self, bucket: str) -> None:
        if bucket not in self._buckets:
            if not self._client.bucket_exists(bucket):
                self._client.make_bucket(bucket)
            self._buckets.add(bucket)
