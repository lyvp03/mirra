"""The try-on job harness: real database and Redis; fake core, storage, provider, fetcher."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from ai_service.api.tryon import get_tryon_service
from ai_service.core.cost import CostGuard, CostRecorder, PriceTable
from ai_service.core.jobs import RedisIdempotencyStore, RedisPubSubNotifier, RedisStreamPublisher
from ai_service.core.settings_provider import StaticSettings
from ai_service.domain.images import ImageValidator
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_tryon import (
    SIGNATURE,
    SIGNATURE_HEADER,
    FakeImageFetcher,
    FakeImageModerator,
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
from tests.catalog_data import variant_id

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
            moderator=FakeImageModerator(),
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
            f"{BASE}/consent", json={"terms_version": "2026-12"}, headers=headers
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
