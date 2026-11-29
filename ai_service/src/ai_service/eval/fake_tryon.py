"""In-memory ObjectStorage and a scripted PersonDetector for tests."""

from __future__ import annotations

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.core.errors import AppError
from ai_service.domain.images import PersonBox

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
