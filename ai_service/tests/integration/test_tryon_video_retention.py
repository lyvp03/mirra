"""VD-01..VD-04 (UC13) and RT-01..RT-03 retention (UC30, B9 NFR09)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from ai_service.services.retention import RetentionService
from tests.integration.test_tryon_jobs import code
from tests.integration.tryon_fixtures import BASE, BOTTOM, TOP, Atelier

pytestmark = pytest.mark.integration


async def video(atelier: Atelier, headers, job_id: str, key: str | None = None):
    return await atelier.client.post(
        f"{BASE}/jobs/{job_id}/video",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
    )


async def job_of(atelier: Atelier, headers, job_id: str) -> dict:
    return (await atelier.client.get(f"{BASE}/jobs/{job_id}", headers=headers)).json()


# --------------------------------------------------------------------------- UC13 video


async def test_vd01_a_video_is_made_from_a_finished_picture(atelier, sessionmaker) -> None:
    lan, photo = await atelier.customer()
    picture = await atelier.finish(lan, photo)

    created = await video(atelier, lan, picture["id"])

    assert created.status_code == 202, created.text
    job = created.json()
    assert (job["kind"], job["status"], job["source_job_id"]) == ("VIDEO", "PENDING", picture["id"])
    assert [i["variant_id"] for i in job["items"]] == [TOP]  # taken from the picture
    await atelier.run(job["id"])
    assert atelier.provider.submitted[-1]["kind"] == "video"
    await atelier.sweeper().run()
    done = await job_of(atelier, lan, job["id"])
    assert done["status"] == "COMPLETED" and ".mp4" in done["result_url"]
    async with sessionmaker() as session:
        features = (await session.execute(text("SELECT feature FROM ai.ai_cost_records"))).all()
    assert sorted(f for (f,) in features) == ["TRYON_IMAGE", "TRYON_VIDEO"]


async def test_vd02_video_quota_is_separate_and_idempotent(atelier) -> None:
    atelier.settings.values["tryon.daily_video_quota"] = 1
    lan, photo = await atelier.customer()
    picture = await atelier.finish(lan, photo)
    key = str(uuid.uuid4())

    first = await video(atelier, lan, picture["id"], key)
    repeat = await video(atelier, lan, picture["id"], key)
    second = await video(atelier, lan, picture["id"])

    assert repeat.json()["id"] == first.json()["id"]
    assert code(second) == (429, "QUOTA_EXCEEDED")
    assert await atelier.quota(lan) == 4  # the image quota is untouched by videos


async def test_vd05_no_video_when_the_provider_makes_none(atelier) -> None:
    """ADR 0041: the quota answer tells the web to hide the button; the route refuses."""
    lan, photo = await atelier.customer()
    picture = await atelier.finish(lan, photo)
    quota = (await atelier.client.get(f"{BASE}/quota", headers=lan)).json()
    assert quota["video_available"] is True

    atelier.provider.supports_video = False
    quota = (await atelier.client.get(f"{BASE}/quota", headers=lan)).json()
    refused = await video(atelier, lan, picture["id"])

    assert quota["video_available"] is False
    assert code(refused) == (503, "FEATURE_DISABLED")
    assert [s["kind"] for s in atelier.provider.submitted] == ["image"]


async def test_vd03_only_a_finished_picture_of_ones_own(atelier) -> None:
    lan, photo = await atelier.customer()
    pending = (await atelier.create(lan, photo, [BOTTOM])).json()
    assert code(await video(atelier, lan, pending["id"])) == (409, "TRYON_NOT_AVAILABLE")
    picture = await atelier.finish(lan, photo)
    stranger, _ = await atelier.customer("x")
    assert code(await video(atelier, stranger, picture["id"])) == (404, "NOT_FOUND")
    clip = (await video(atelier, lan, picture["id"])).json()
    assert code(await video(atelier, lan, clip["id"])) == (409, "TRYON_NOT_AVAILABLE")


async def test_vd04_deleting_the_photo_stops_and_removes_videos(atelier) -> None:
    lan, photo = await atelier.customer()
    picture = await atelier.finish(lan, photo)
    clip = (await video(atelier, lan, picture["id"])).json()
    await atelier.client.delete(f"{BASE}/photos/{photo}", headers=lan)

    await atelier.run(clip["id"])

    done = await job_of(atelier, lan, clip["id"])
    assert (done["status"], done["error_code"]) == ("FAILED", "PROVIDER_ERROR")
    assert atelier.storage.objects == {}


# --------------------------------------------------------------------------- UC30 retention


def retention(atelier: Atelier) -> RetentionService:
    return RetentionService(atelier.uow_factory, atelier.storage, atelier.settings, bucket="tryon")


async def test_uc30_files_older_than_30_days_go_rows_stay(atelier, sessionmaker) -> None:
    lan, photo = await atelier.customer()
    done = await atelier.finish(lan, photo)
    service = retention(atelier)

    assert await service.purge_expired(datetime.now(UTC) + timedelta(days=29)) == 0
    assert await service.purge_expired(datetime.now(UTC) + timedelta(days=31)) == 2

    assert atelier.storage.objects == {}
    assert (await atelier.client.get(f"{BASE}/photos", headers=lan)).json() == []
    job = await job_of(atelier, lan, done["id"])
    assert job["status"] == "COMPLETED" and job["result_url"] is None
    async with sessionmaker() as session:
        rows = await session.scalar(text("SELECT count(*) FROM ai.user_photos"))
    assert rows == 1
    assert await service.purge_expired(datetime.now(UTC) + timedelta(days=31)) == 0


async def test_uc30_the_retention_period_is_a_setting(atelier) -> None:
    await atelier.customer()
    atelier.settings.values["photo.retention_days"] = 1
    assert await retention(atelier).purge_expired(datetime.now(UTC) + timedelta(days=2)) == 1


async def test_uc30_one_broken_file_does_not_keep_the_others(atelier, caplog) -> None:
    lan, first = await atelier.customer("one")
    await atelier.photo(lan, "two")
    broken = next(key for key in atelier.storage.objects if first in key[1])
    delete = atelier.storage.delete

    async def flaky(bucket: str, key: str) -> None:
        if (bucket, key) == broken:
            raise OSError("disk error")
        await delete(bucket, key)

    atelier.storage.delete = flaky
    later = datetime.now(UTC) + timedelta(days=31)
    assert await retention(atelier).purge_expired(later) == 1
    assert list(atelier.storage.objects) == [broken]
    assert "could not delete" in caplog.text
    atelier.storage.delete = delete  # the next day it works
    assert await retention(atelier).purge_expired(later) == 1
