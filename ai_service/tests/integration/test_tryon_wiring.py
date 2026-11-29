"""The API and the worker assemble the try-on parts from their adapters."""

from __future__ import annotations

import asyncio

import pytest

from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import (
    FakeImageFetcher,
    FakePersonDetector,
    FakeTryOnProvider,
    InMemoryStorage,
)
from ai_service.main import create_app
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from ai_service.workers.app import TryOnAdapters, create_scheduler, run_worker, worker_services
from tests.conftest import build_settings

pytestmark = pytest.mark.integration


async def lifespan_service(settings, **adapters):
    app = create_app(settings, **adapters)
    async with app.router.lifespan_context(app):
        return app.state.tryon_service


async def test_api_enables_jobs_only_with_core_and_a_provider(settings) -> None:
    storage, detector = InMemoryStorage(), FakePersonDetector()
    common = {"storage": storage, "person_detector": detector}
    photos_only = await lifespan_service(settings, **common)
    assert photos_only is not None and photos_only._jobs is None

    full = await lifespan_service(
        settings,
        **common,
        core=FakeCoreApiClient(),
        embedder=FakeEmbeddingProvider(EMBEDDING_DIMENSIONS),
        tryon_provider=FakeTryOnProvider(),
    )
    assert full is not None and full._jobs is not None


async def test_worker_adds_the_job_consumer_and_the_sweeper(migrated_db) -> None:
    settings = build_settings()
    core, embedder = FakeCoreApiClient(), FakeEmbeddingProvider(EMBEDDING_DIMENSIONS)
    adapters = TryOnAdapters(InMemoryStorage(), FakeTryOnProvider(), FakeImageFetcher())
    async with worker_services(settings, core, embedder, adapters) as services:
        streams = [c.stream for c in services.consumers]
        assert streams[-1] == "mirra:jobs:tryon"
        jobs = [job.id for job in create_scheduler(services).get_jobs()]
        assert jobs == ["checkpoint-cleanup", "photo-retention", "tryon-sweep"]
        await services.sweeper.run()  # nothing waiting: a no-op
        for number, consumer in enumerate(services.consumers):
            consumer.stream = f"test:wiring:{number}"
        stop = asyncio.Event()
        task = asyncio.create_task(run_worker(services, stop))
        await asyncio.sleep(0.2)
        stop.set()
        await asyncio.wait_for(task, timeout=15)
