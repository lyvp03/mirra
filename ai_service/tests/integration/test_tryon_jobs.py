"""JB-02..JB-12 (B9 F1, F3, F4): try-on jobs over HTTP with the real database and Redis; fake
core, storage, provider and fetcher. The runners and the sweeper are driven directly."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text

from ai_service.api.tryon import get_tryon_service
from ai_service.core.cost import CostGuard, CostRecorder, PriceTable
from ai_service.core.jobs import RedisIdempotencyStore, RedisPubSubNotifier, RedisStreamPublisher
from ai_service.core.redis import create_consumer_redis
from ai_service.core.settings_provider import StaticSettings
from ai_service.domain.images import ImageValidator
from ai_service.domain.tryon import ProviderResult, ProviderState
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_tryon import (
    SIGNATURE,
    SIGNATURE_HEADER,
    FakeImageFetcher,
    FakePersonDetector,
    FakeTryOnProvider,
    InMemoryStorage,
    placeholder,
)
from ai_service.main import create_app
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.tryon import JOB_STREAM, TryOnJobDeps, TryOnService
from ai_service.services.tryon_results import TryOnResults
from ai_service.services.tryon_runners import RunnerDeps, TryOnRunners, TryOnSweeper
from ai_service.workers.tryon_jobs import TryOnJobConsumer
from tests.catalog_data import variant_id
from tests.conftest import build_settings
from tests.integration.chat_harness import sse_events

pytestmark = pytest.mark.integration

BASE = "/ai/v1/tryon"
TOP = variant_id("aurelia-top", "Đỏ", "M")
BOTTOM = variant_id("florence-skirt", "Be", "M")
DRESS = variant_id("lily-mini-dress", "Kem", "M")
BAG = variant_id("birdie-bag", "Hồng", "Freesize")
SOLD_OUT_TOP = variant_id("fleur-top", "Kem", "L")
SET_TOP = variant_id("daisy-top", "Kem hoa nhí", "M")
SET_SKIRT = variant_id("daisy-skirt", "Kem hoa nhí", "M")


class Atelier:
    def __init__(self, uow_factory, redis, make_token) -> None:
        self.core = FakeCoreApiClient()
        self.storage = InMemoryStorage()
        self.provider = FakeTryOnProvider()
        self.fetcher = FakeImageFetcher()
        self.settings = StaticSettings()
        self.uow_factory = uow_factory
        self.redis = redis
        self._make_token = make_token
        costs = CostRecorder(SqlCostStore(uow_factory), PriceTable(units={"fake:tryon": 0.075}))
        notifier = RedisPubSubNotifier(redis, tick_seconds=0.2)
        self.results = TryOnResults(
            uow_factory, self.storage, notifier, costs, bucket="tryon", provider_id="fake:tryon"
        )
        deps = RunnerDeps(
            uow_factory,
            self.core,
            self.storage,
            self.fetcher,
            self.provider,
            self.results,
            bucket="tryon",
            callback_url="http://ai/ai/v1/webhooks/tryon",
        )
        self.runners = TryOnRunners.build(deps)
        self.service = TryOnService(
            uow_factory,
            self.storage,
            ImageValidator(FakePersonDetector()),
            self.settings,
            jobs=TryOnJobDeps(
                core=self.core,
                provider=self.provider,
                queue=RedisStreamPublisher(redis),
                notifier=notifier,
                idempotency=RedisIdempotencyStore(redis),
                guard=CostGuard(SqlCostStore(uow_factory), self.settings),
                results=self.results,
            ),
        )
        self.client: httpx.AsyncClient

    def user(self, sub: str | None = None) -> dict[str, str]:
        token = self._make_token(sub=sub or str(uuid.uuid4()), role="CUSTOMER")
        return {"Authorization": f"Bearer {token}"}

    async def customer(self, colour: str = "me") -> tuple[dict[str, str], str]:
        """A consenting customer with one saved photo."""
        headers = self.user()
        await self.client.post(
            f"{BASE}/consent", json={"terms_version": "2026-11"}, headers=headers
        )
        return headers, await self.photo(headers, colour)

    async def photo(self, headers, colour: str = "me") -> str:
        files = {"file": ("me.jpg", placeholder(colour), "image/jpeg")}
        response = await self.client.post(f"{BASE}/photos", files=files, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def create(self, headers, photo, variants=(TOP,), kind="IMAGE", key=None):
        body = {"kind": kind, "photo_id": photo, "variant_ids": list(variants)}
        return await self.client.post(
            f"{BASE}/jobs",
            json=body,
            headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        )

    async def run(self, job_id: str) -> None:
        await self.runners.run(self.uow_factory, UUID(job_id))

    async def finish(self, headers, photo, variants=(TOP,), kind="IMAGE") -> dict:
        """Create, run and complete a job."""
        job = (await self.create(headers, photo, variants, kind)).json()
        await self.run(job["id"])
        await self.sweeper().run()
        return (await self.client.get(f"{BASE}/jobs/{job['id']}", headers=headers)).json()

    def sweeper(self, later: timedelta = timedelta()) -> TryOnSweeper:
        return TryOnSweeper(
            self.uow_factory,
            self.provider,
            self.results,
            clock=lambda: datetime.now(UTC) + later,
        )

    async def webhook(self, body: dict, signature: str = SIGNATURE):
        return await self.client.post(
            "/ai/v1/webhooks/tryon",
            content=json.dumps(body),
            headers={SIGNATURE_HEADER: signature},
        )

    async def quota(self, headers) -> int:
        return (await self.client.get(f"{BASE}/quota", headers=headers)).json()["image_remaining"]

    async def queued(self) -> list[str]:
        entries = await self.redis.xrange(JOB_STREAM)
        return [json.loads(fields["data"])["job_id"] for _, fields in entries]


@pytest.fixture
async def atelier(settings, sessionmaker, uow_factory, redis, make_token) -> AsyncIterator[Atelier]:
    await redis.delete(JOB_STREAM)
    async for key in redis.scan_iter("ai:idem:*"):
        await redis.delete(key)
    studio = Atelier(uow_factory, redis, make_token)
    app = create_app(settings)
    app.dependency_overrides[get_tryon_service] = lambda: studio.service
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        studio.client = client
        yield studio
    await redis.delete(JOB_STREAM)


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def costs(sessionmaker) -> list[tuple]:
    async with sessionmaker() as session:
        rows = await session.execute(
            text("SELECT feature, units, cost_usd::text FROM ai.ai_cost_records")
        )
        return [tuple(r) for r in rows]


# --------------------------------------------------------------------------- F1: one image


async def test_f1_a_job_runs_completes_and_uses_one_quota(atelier, sessionmaker) -> None:
    lan, photo = await atelier.customer()
    assert await atelier.quota(lan) == 5

    created = await atelier.create(lan, photo)

    assert created.status_code == 202, created.text
    job = created.json()
    assert job["status"] == "PENDING" and job["result_url"] is None
    assert job["items"] == [{"variant_id": TOP, "product_name": "Aurelia Top", "color": "Đỏ"}]
    assert await atelier.queued() == [job["id"]]
    assert await atelier.quota(lan) == 4  # in flight counts (ADR 0012)

    await atelier.run(job["id"])
    [sent] = atelier.provider.submitted
    assert sent["callback_url"].endswith("/ai/v1/webhooks/tryon")
    assert atelier.fetcher.fetched == [atelier.core.store.variant_info(TOP)["tryon_image_url"]]
    response = await atelier.webhook({"ref": sent["ref"], "state": "COMPLETED"})
    assert response.status_code == 204, response.text

    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert done["status"] == "COMPLETED" and done["result_url"].endswith("?ttl=900")
    assert done["completed_at"] and done["error_code"] is None
    assert len(atelier.storage.objects) == 2  # the photo and the result
    assert await costs(sessionmaker) == [("TRYON_IMAGE", 1, "0.0750")]


async def test_jb06_redelivery_submits_once(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    await atelier.run(job["id"])
    await atelier.run(job["id"])
    assert len(atelier.provider.submitted) == 1


# --------------------------------------------------------------------------- JB-02 rules


@pytest.mark.parametrize(
    ("kind", "variants", "expected"),
    [
        ("IMAGE", [BAG], (409, "TRYON_NOT_AVAILABLE")),
        ("IMAGE", [str(uuid.UUID(int=1))], (409, "TRYON_NOT_AVAILABLE")),
        ("IMAGE", [TOP, BOTTOM], (422, "VALIDATION_ERROR")),
        ("SET_IMAGE", [TOP], (409, "INVALID_SET")),
        ("SET_IMAGE", [TOP, TOP], (409, "INVALID_SET")),
        ("SET_IMAGE", [TOP, DRESS], (409, "INVALID_SET")),  # BR20
        ("SET_IMAGE", [SOLD_OUT_TOP, BOTTOM], (409, "SET_UNAVAILABLE")),
    ],
)
async def test_jb02_invalid_requests_create_nothing(atelier, kind, variants, expected) -> None:
    lan, photo = await atelier.customer()
    assert code(await atelier.create(lan, photo, variants, kind)) == expected
    assert await atelier.queued() == [] and await atelier.quota(lan) == 5


async def test_jb02_photo_consent_key_and_switches(atelier) -> None:
    lan, photo = await atelier.customer()
    other, _ = await atelier.customer("other")
    assert code(await atelier.create(other, photo)) == (404, "NOT_FOUND")
    no_key = await atelier.client.post(
        f"{BASE}/jobs",
        json={"kind": "IMAGE", "photo_id": photo, "variant_ids": [TOP]},
        headers=lan,
    )
    assert code(no_key) == (422, "VALIDATION_ERROR")
    atelier.settings.values["tryon.terms_version"] = "2027-01"
    assert code(await atelier.create(lan, photo)) == (403, "CONSENT_REQUIRED")
    del atelier.settings.values["tryon.terms_version"]
    atelier.settings.values["ai.budget_usd_month"] = 0  # NFR13
    assert code(await atelier.create(lan, photo)) == (503, "AI_BUDGET_EXCEEDED")


# --------------------------------------------------------------------------- quota (F3)


async def test_f3_and_jb05_the_limit_holds_under_concurrency(atelier) -> None:
    atelier.settings.values["tryon.daily_image_quota"] = 2
    lan, photo = await atelier.customer()
    variants = [TOP, BOTTOM, DRESS, SET_TOP, SET_SKIRT]

    responses = await asyncio.gather(*(atelier.create(lan, photo, [v]) for v in variants))

    assert sorted(r.status_code for r in responses) == [202, 202, 429, 429, 429]
    refused = next(r for r in responses if r.status_code == 429).json()
    assert refused["code"] == "QUOTA_EXCEEDED" and refused["reset_at"].endswith("+07:00")


async def test_jb08_a_failed_job_gives_the_use_back(atelier, sessionmaker) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    await atelier.run(job["id"])
    ref = atelier.provider.submitted[0]["ref"]

    await atelier.webhook({"ref": ref, "state": "FAILED", "error": "no garment"})

    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert (done["status"], done["error_code"]) == ("FAILED", "PROVIDER_ERROR")
    assert await atelier.quota(lan) == 5 and await costs(sessionmaker) == []


async def test_jb08_a_refused_submission_and_a_missing_garment_fail_the_job(atelier) -> None:
    lan, photo = await atelier.customer()
    first = (await atelier.create(lan, photo)).json()
    atelier.provider.fail_submit = RuntimeError("provider 500")
    await atelier.run(first["id"])
    atelier.provider.fail_submit = None
    second = (await atelier.create(lan, photo, [BOTTOM])).json()
    atelier.fetcher.missing.add(atelier.core.store.variant_info(BOTTOM)["tryon_image_url"])
    await atelier.run(second["id"])

    for job in (first, second):
        done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
        assert (done["status"], done["error_code"]) == ("FAILED", "PROVIDER_ERROR")
    assert atelier.provider.submitted == []


# --------------------------------------------------------------------------- JB-03, JB-04


async def test_jb03_the_same_request_again_returns_the_result_without_quota(atelier) -> None:
    lan, photo = await atelier.customer()
    done = await atelier.finish(lan, photo)

    again = await atelier.create(lan, photo)

    assert again.status_code == 200 and again.json()["id"] == done["id"]
    assert await atelier.quota(lan) == 4 and len(atelier.provider.submitted) == 1
    # The same picture uploaded again hits the cache too (it is found by its bytes).
    copy = await atelier.photo(lan, "me")
    assert (await atelier.create(lan, copy)).status_code == 200


async def test_jb04_one_idempotency_key_makes_one_job(atelier) -> None:
    lan, photo = await atelier.customer()
    key = str(uuid.uuid4())
    responses = await asyncio.gather(*(atelier.create(lan, photo, key=key) for _ in range(4)))
    assert {r.status_code for r in responses} == {202}
    assert len({r.json()["id"] for r in responses}) == 1
    assert len(await atelier.queued()) == 1 and await atelier.quota(lan) == 4


# --------------------------------------------------------------------------- sets (F4)


async def test_f4_a_set_is_composed_run_once_and_costs_one_use(atelier) -> None:
    lan, photo = await atelier.customer()
    done = await atelier.finish(lan, photo, [BOTTOM, TOP], "SET_IMAGE")

    assert done["status"] == "COMPLETED" and len(done["items"]) == 2
    urls = [atelier.core.store.variant_info(v)["tryon_image_url"] for v in (TOP, BOTTOM)]
    assert atelier.fetcher.fetched == urls  # the top first
    assert len(atelier.provider.submitted) == 1 and await atelier.quota(lan) == 4


async def test_f4_a_set_shot_in_one_photo_is_sent_as_it_is(atelier) -> None:
    lan, photo = await atelier.customer()
    await atelier.finish(lan, photo, [SET_TOP, SET_SKIRT], "SET_IMAGE")
    [url] = atelier.fetcher.fetched  # one shared reference image (ADR 0003)
    assert atelier.provider.submitted[0]["garment"] == placeholder(url)


# --------------------------------------------------------------------------- JB-07, JB-09


async def test_jb07_webhook_signature_and_repeats(atelier, sessionmaker) -> None:
    lan, photo = await atelier.customer()
    done = await atelier.finish(lan, photo)
    ref = atelier.provider.submitted[0]["ref"]

    forged = await atelier.webhook({"ref": ref, "state": "FAILED"}, signature="wrong")
    assert code(forged) == (400, "INVALID_SIGNATURE")
    repeat = await atelier.webhook({"ref": ref, "state": "FAILED"})
    unknown = await atelier.webhook({"ref": "nobody", "state": "COMPLETED"})

    assert (repeat.status_code, unknown.status_code) == (204, 204)
    after = (await atelier.client.get(f"{BASE}/jobs/{done['id']}", headers=lan)).json()
    assert after["status"] == "COMPLETED" and len(await costs(sessionmaker)) == 1


async def test_jb09_a_stale_job_is_asked_once_then_times_out(atelier) -> None:
    atelier.provider.supports_webhook = True
    atelier.provider.default_state = ProviderState.PENDING
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    never_ran = (await atelier.create(lan, photo, [BOTTOM])).json()
    await atelier.run(job["id"])

    await atelier.sweeper(timedelta(minutes=9)).run()
    assert atelier.provider.fetched == []  # webhooks: nothing to poll before the deadline
    await atelier.sweeper(timedelta(minutes=11)).run()

    assert len(atelier.provider.fetched) == 1
    for each in (job, never_ran):
        done = (await atelier.client.get(f"{BASE}/jobs/{each['id']}", headers=lan)).json()
        assert (done["status"], done["error_code"]) == ("FAILED", "TIMEOUT")
    assert await atelier.quota(lan) == 5


async def test_jb09_a_lost_webhook_does_not_waste_a_finished_result(atelier) -> None:
    atelier.provider.supports_webhook = True
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    await atelier.run(job["id"])

    await atelier.sweeper(timedelta(minutes=11)).run()

    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert done["status"] == "COMPLETED"


async def test_jb09_a_result_that_is_not_a_picture_fails(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    await atelier.run(job["id"])
    ref = atelier.provider.submitted[0]["ref"]
    atelier.provider.results[ref] = ProviderResult(ref, ProviderState.COMPLETED, b"<html>")

    await atelier.sweeper().run()

    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert (done["status"], done["error_code"]) == ("FAILED", "INVALID_RESULT")
    assert len(atelier.storage.objects) == 1  # only the photo


# --------------------------------------------------------------------------- JB-10 stream


async def test_jb10_the_stream_follows_the_job_to_its_end(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()

    async def work() -> None:
        await asyncio.sleep(0.3)
        await atelier.run(job["id"])
        await asyncio.sleep(0.3)
        await atelier.sweeper().run()

    worker = asyncio.create_task(work())
    response = await asyncio.wait_for(
        atelier.client.get(f"{BASE}/jobs/{job['id']}/stream", headers=lan), timeout=20
    )
    await worker

    events = sse_events(response.text)
    assert [kind for kind, _ in events] == ["job.status", "job.status", "job.completed"]
    assert [data["status"] for _, data in events[:2]] == ["PENDING", "PROCESSING"]
    assert events[-1][1]["job"]["result_url"]
    # Opening it again afterwards answers at once with the final state.
    again = await atelier.client.get(f"{BASE}/jobs/{job['id']}/stream", headers=lan)
    assert [kind for kind, _ in sse_events(again.text)] == ["job.completed"]


async def test_jb10_only_the_owner_may_follow(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    stranger, _ = await atelier.customer("x")
    for path in (f"{BASE}/jobs/{job['id']}", f"{BASE}/jobs/{job['id']}/stream"):
        response = await atelier.client.get(path, headers=stranger)
        assert code(response) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- JB-11 history


async def test_jb11_history_lists_results_and_deleting_the_photo_removes_them(atelier) -> None:
    lan, photo = await atelier.customer()
    first = await atelier.finish(lan, photo)
    second = await atelier.finish(lan, photo, [BOTTOM])
    await atelier.create(lan, photo, [DRESS])  # still pending: not in history

    page = (await atelier.client.get(f"{BASE}/history", headers=lan)).json()
    assert [j["id"] for j in page["items"]] == [second["id"], first["id"]]
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 2)

    await atelier.client.delete(f"{BASE}/photos/{photo}", headers=lan)

    assert atelier.storage.objects == {}
    assert (await atelier.client.get(f"{BASE}/history", headers=lan)).json()["total"] == 0
    job = (await atelier.client.get(f"{BASE}/jobs/{first['id']}", headers=lan)).json()
    assert job["status"] == "COMPLETED" and job["result_url"] is None  # kept for statistics


async def test_jb11_a_result_for_a_deleted_photo_is_not_stored(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    await atelier.run(job["id"])
    await atelier.client.delete(f"{BASE}/photos/{photo}", headers=lan)

    await atelier.sweeper().run()

    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert done["status"] == "COMPLETED" and done["result_url"] is None
    assert atelier.storage.objects == {}


# --------------------------------------------------------------------------- JB-12 queue


async def test_jb12_the_consumer_runs_queued_jobs(atelier) -> None:
    lan, photo = await atelier.customer()
    job = (await atelier.create(lan, photo)).json()
    client = create_consumer_redis(build_settings(), block_ms=100)
    consumer = TryOnJobConsumer(client, "t", atelier.runners, atelier.uow_factory, block_ms=100)
    task = asyncio.create_task(consumer.run())
    try:
        for _ in range(100):
            if atelier.provider.submitted:
                break
            await asyncio.sleep(0.05)
        assert len(atelier.provider.submitted) == 1
    finally:
        consumer.stop()
        await task
        await client.aclose()
    done = (await atelier.client.get(f"{BASE}/jobs/{job['id']}", headers=lan)).json()
    assert done["status"] == "PROCESSING"
