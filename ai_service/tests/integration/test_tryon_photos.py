"""TF-03..TF-07 (B9 F5): consent and saved photos over HTTP, real database, fake storage."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text

from ai_service.api.tryon import get_tryon_service
from ai_service.core.settings_provider import StaticSettings
from ai_service.domain.images import ImageValidator
from ai_service.eval.fake_tryon import (
    FakeImageModerator,
    FakePersonDetector,
    InMemoryStorage,
)
from ai_service.main import create_app
from ai_service.services.tryon import TryOnService
from tests.images import opened, picture

pytestmark = pytest.mark.integration

BASE = "/ai/v1/tryon"


class Studio:
    def __init__(self, client, make_token, storage, detector, settings, moderator) -> None:
        self.moderator = moderator
        self.client = client
        self._make_token = make_token
        self.storage = storage
        self.detector = detector
        self.settings = settings

    def user(self, sub: str | None = None, role: str = "CUSTOMER", verified: bool = True):
        claims = {"email_verified": verified}
        token = self._make_token(sub=sub or str(uuid.uuid4()), role=role, overrides=claims)
        return {"Authorization": f"Bearer {token}"}

    async def consenting(self) -> dict[str, str]:
        headers = self.user()
        response = await self.client.post(
            f"{BASE}/consent", json={"terms_version": "2026-12"}, headers=headers
        )
        assert response.status_code == 204, response.text
        return headers

    async def upload(self, headers, data: bytes | None = None):
        files = {"file": ("me.jpg", data or picture(metadata=True), "image/jpeg")}
        return await self.client.post(f"{BASE}/photos", files=files, headers=headers)


@pytest.fixture
async def studio(settings, sessionmaker, uow_factory, make_token) -> AsyncIterator[Studio]:
    storage, detector, runtime = InMemoryStorage(), FakePersonDetector(), StaticSettings()
    moderator = FakeImageModerator()
    service = TryOnService(
        uow_factory, storage, ImageValidator(detector), runtime, moderator=moderator
    )
    app = create_app(settings)
    app.dependency_overrides[get_tryon_service] = lambda: service
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield Studio(client, make_token, storage, detector, runtime, moderator)


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


# --------------------------------------------------------------------------- TF-03 consent


async def test_tf03_f5_no_upload_without_consent(studio: Studio) -> None:
    lan = studio.user()
    status = await studio.client.get(f"{BASE}/consent", headers=lan)
    assert status.json() == {"terms_version": "2026-12", "accepted": False, "accepted_at": None}
    assert code(await studio.upload(lan)) == (403, "CONSENT_REQUIRED")
    assert studio.storage.objects == {} and studio.detector.seen == []


async def test_tf03_consent_is_per_terms_version(studio: Studio) -> None:
    lan = await studio.consenting()
    await studio.client.post(f"{BASE}/consent", json={"terms_version": "2026-12"}, headers=lan)
    assert (await studio.client.get(f"{BASE}/consent", headers=lan)).json()["accepted"]

    studio.settings.values["tryon.terms_version"] = "2027-01"  # new terms
    assert not (await studio.client.get(f"{BASE}/consent", headers=lan)).json()["accepted"]
    assert code(await studio.upload(lan)) == (403, "CONSENT_REQUIRED")
    old = await studio.client.post(
        f"{BASE}/consent", json={"terms_version": "2026-12"}, headers=lan
    )
    assert code(old) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- upload and list


async def test_tf02_upload_stores_a_clean_photo_and_signs_its_url(studio: Studio) -> None:
    lan = await studio.consenting()
    response = await studio.upload(lan)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["url"].endswith("?ttl=900")
    [((bucket, key), (data, content_type))] = studio.storage.objects.items()
    assert bucket == "tryon" and key.endswith(f"{body['id']}.jpg")
    assert content_type == "image/jpeg" and b"SecretPhone" not in data
    listed = await studio.client.get(f"{BASE}/photos", headers=lan)
    assert [p["id"] for p in listed.json()] == [body["id"]]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"hello", (415, "UNSUPPORTED_FILE_TYPE")),
        (b"x" * (5 * 1024 * 1024 + 1), (413, "FILE_TOO_LARGE")),
    ],
)
async def test_f2_bad_files_store_nothing(studio: Studio, data, expected) -> None:
    lan = await studio.consenting()
    assert code(await studio.upload(lan, data)) == expected
    assert studio.storage.objects == {}


async def test_f2_a_photo_without_one_person_is_refused_with_advice(studio: Studio) -> None:
    lan = await studio.consenting()
    studio.detector.people = []
    response = await studio.upload(lan)
    assert code(response) == (400, "INVALID_PERSON_PHOTO")
    assert "Không thấy người" in response.json()["detail"]
    assert studio.storage.objects == {}


# --------------------------------------------------------------------------- TF-04, TF-05


async def test_tf04_at_most_three_photos_even_when_uploaded_together(studio: Studio) -> None:
    lan = await studio.consenting()
    responses = await asyncio.gather(*(studio.upload(lan) for _ in range(5)))
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201, 201, 201, 409, 409]
    assert len(studio.storage.objects) == 3
    assert code(await studio.upload(lan)) == (409, "PHOTO_LIMIT_REACHED")


async def test_tf05_delete_removes_the_file_and_frees_a_slot(studio, sessionmaker) -> None:
    lan = await studio.consenting()
    ids = [(await studio.upload(lan)).json()["id"] for _ in range(3)]
    gone = await studio.client.delete(f"{BASE}/photos/{ids[0]}", headers=lan)
    assert gone.status_code == 204
    assert len(studio.storage.objects) == 2
    again = await studio.client.delete(f"{BASE}/photos/{ids[0]}", headers=lan)
    assert code(again) == (404, "NOT_FOUND")
    assert (await studio.upload(lan)).status_code == 201
    async with sessionmaker() as session:  # the row stays, marked deleted (B4)
        deleted = await session.scalar(
            text("SELECT count(*) FROM ai.user_photos WHERE deleted_at IS NOT NULL")
        )
    assert deleted == 1


async def test_tf06_another_customer_cannot_see_or_delete(studio: Studio) -> None:
    lan = await studio.consenting()
    photo = (await studio.upload(lan)).json()["id"]
    other = await studio.consenting()
    assert (await studio.client.get(f"{BASE}/photos", headers=other)).json() == []
    response = await studio.client.delete(f"{BASE}/photos/{photo}", headers=other)
    assert code(response) == (404, "NOT_FOUND")
    assert len(studio.storage.objects) == 1


# --------------------------------------------------------------------------- TF-06 who may call


@pytest.mark.parametrize(
    ("role", "verified", "expected"),
    [
        ("STAFF", True, (403, "FORBIDDEN")),
        ("ADMIN", True, (403, "FORBIDDEN")),
        ("CUSTOMER", False, (403, "EMAIL_NOT_VERIFIED")),
    ],
)
async def test_tf06_verified_customers_only(studio, role, verified, expected) -> None:
    headers = studio.user(role=role, verified=verified)
    assert code(await studio.client.get(f"{BASE}/consent", headers=headers)) == expected
    assert code(await studio.upload(headers)) == expected


async def test_tf06_anonymous_and_switched_off(studio: Studio) -> None:
    assert (await studio.client.get(f"{BASE}/photos")).status_code == 401
    studio.settings.values["tryon.enabled"] = False
    response = await studio.client.get(f"{BASE}/photos", headers=studio.user())
    assert code(response) == (503, "FEATURE_DISABLED")


async def test_without_storage_the_routes_are_disabled(settings, make_token) -> None:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"Authorization": f"Bearer {make_token(sub=str(uuid.uuid4()))}"}
            response = await client.get(f"{BASE}/photos", headers=headers)
    assert code(response) == (503, "FEATURE_DISABLED")


# --------------------------------------------------------------------------- SM-01..SM-03


async def test_sm01_a_sensitive_photo_is_refused_and_not_kept(studio: Studio, sessionmaker) -> None:
    lan = await studio.consenting()
    studio.moderator.found = ["sexual"]

    refused = await studio.upload(lan)

    assert code(refused) == (400, "INVALID_PERSON_PHOTO")
    assert "không phù hợp" in refused.json()["detail"]
    assert studio.storage.objects == {}
    async with sessionmaker() as session:
        assert (await session.execute(text("SELECT count(*) FROM ai.user_photos"))).scalar() == 0


async def test_sm02_no_judgement_no_photo(studio: Studio) -> None:
    lan = await studio.consenting()
    studio.moderator.unavailable = True

    refused = await studio.upload(lan)

    assert code(refused) == (503, "FEATURE_DISABLED")
    assert studio.storage.objects == {}


async def test_sm03_only_a_checked_clean_copy_leaves_the_service(studio: Studio) -> None:
    lan = await studio.consenting()
    studio.detector.people = []
    assert code(await studio.upload(lan)) == (400, "INVALID_PERSON_PHOTO")
    assert studio.moderator.seen == []  # refused here: nothing was sent out

    studio.detector.people = FakePersonDetector().people
    large = picture(size=(2400, 3200), metadata=True)
    assert (await studio.upload(lan, large)).status_code == 201

    [sent] = studio.moderator.seen
    assert opened(sent).format == "JPEG" and max(opened(sent).size) == 1536
    assert b"SecretPhone" not in sent
