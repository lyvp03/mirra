"""ai-worker (B3 5-2): index sync, settings refresh and the nightly jobs.

Commands: `run` (default), `reindex` (rebuild every search document, B5 6-2), `cleanup` (the
checkpoint job once) and `purge` (delete expired photos and results once, UC30).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_settings import CoreSettingsProvider
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.image_fetcher import ImageFetcher
from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.composition import (
    create_core,
    create_cost_recorder,
    create_embedder,
    create_image_fetcher,
    create_person_detector,
    create_realtime_provider,
    create_storage,
    create_tryon_provider,
    tryon_callback_url,
)
from ai_service.core.checkpoint import create_checkpoint_pool, ensure_compatible_loop
from ai_service.core.config import Settings, ensure_production_ready
from ai_service.core.cost import CostGuard
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.jobs import RedisPubSubNotifier
from ai_service.core.logging import configure_logging
from ai_service.core.redis import create_consumer_redis, create_redis
from ai_service.core.streams import StreamConsumer
from ai_service.core.telemetry import (
    instrument_engine,
    setup_telemetry,
    shutdown_telemetry,
)
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.chat import VN_TZ
from ai_service.domain.images import ImageValidator
from ai_service.repositories.ai_cost_record import SqlCostStore
from ai_service.services.retention import RetentionService
from ai_service.services.search_index import SearchIndexService
from ai_service.services.tryon_results import TryOnResults
from ai_service.services.tryon_runners import RunnerDeps, TryOnRunners, TryOnSweeper
from ai_service.services.webcam import WebcamDeps, WebcamService
from ai_service.workers.checkpoint_cleanup import CheckpointCleanupJob
from ai_service.workers.index_sync import IndexSyncConsumer
from ai_service.workers.settings_sync import SettingsConsumer
from ai_service.workers.tryon_jobs import TryOnJobConsumer
from ai_service.workers.webcam_sweep import WebcamSweepJob

logger = logging.getLogger(__name__)

BLOCK_MS = 5000
CLEANUP_HOUR = 3  # Vietnam time, when nobody chats
RETENTION_HOUR = 4
COMMANDS = ("run", "reindex", "cleanup", "purge")


@dataclass(frozen=True)
class TryOnAdapters:
    """What the try-on jobs need besides core; without it the worker runs no try-on job."""

    storage: ObjectStorage
    provider: TryOnProvider
    fetcher: ImageFetcher


@dataclass
class WorkerServices:
    search: SearchIndexService
    cleanup: CheckpointCleanupJob
    consumers: list[StreamConsumer]
    sweeper: TryOnSweeper | None = None
    sweep_seconds: int = 15
    retention: RetentionService | None = None
    webcam_sweep: WebcamSweepJob | None = None


@asynccontextmanager
async def worker_services(
    settings: Settings,
    core: CoreApiClient,
    embedder: EmbeddingProvider,
    tryon: TryOnAdapters | None = None,
    realtime: RealtimeTryOnProvider | None = None,
) -> AsyncIterator[WorkerServices]:
    ensure_compatible_loop()
    setup_telemetry(settings, "ai-worker")
    engine = create_engine(settings)
    instrument_engine(engine)
    sessionmaker = create_sessionmaker(engine)
    redis = create_redis(settings)
    stream_clients = [create_consumer_redis(settings, block_ms=BLOCK_MS) for _ in range(3)]
    pool = create_checkpoint_pool(settings.database_url)
    try:
        await pool.open()
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()

        def uow_factory() -> SqlAlchemyUnitOfWork:
            return SqlAlchemyUnitOfWork(sessionmaker)

        provider = CoreSettingsProvider(core, redis)
        costs = create_cost_recorder(settings, uow_factory)
        search = SearchIndexService(
            core, embedder, uow_factory, settings.embedding_dimensions, costs
        )
        name = f"{socket.gethostname()}-{os.getpid()}"
        services = WorkerServices(
            search=search,
            cleanup=CheckpointCleanupJob(
                checkpointer,
                uow_factory,
                provider,
                default_idle_days=settings.chat_conversation_idle_days,
            ),
            consumers=[
                IndexSyncConsumer(stream_clients[0], name, search, block_ms=BLOCK_MS),
                SettingsConsumer(stream_clients[1], name, provider, block_ms=BLOCK_MS),
            ],
            sweep_seconds=settings.tryon_poll_seconds,
        )
        storage = tryon.storage if tryon else create_storage(settings)
        if storage is not None:  # photos expire even without a try-on provider (UC30)
            services.retention = RetentionService(
                uow_factory, storage, provider, bucket=settings.minio_tryon_bucket
            )
        if realtime is not None and storage is not None:
            services.webcam_sweep = WebcamSweepJob(
                WebcamService(
                    WebcamDeps(
                        uow_factory,
                        core,
                        realtime,
                        tryon.fetcher if tryon else create_image_fetcher(settings),
                        storage,
                        provider,
                        costs,
                        CostGuard(SqlCostStore(uow_factory), provider),
                        ImageValidator(create_person_detector(settings)),
                        bucket=settings.minio_tryon_bucket,
                    )
                )
            )
        if tryon is not None:
            results = TryOnResults(
                uow_factory,
                tryon.storage,
                RedisPubSubNotifier(redis),
                costs,
                bucket=settings.minio_tryon_bucket,
                provider_id=tryon.provider.model_id,
            )
            deps = RunnerDeps(
                uow_factory,
                core,
                tryon.storage,
                tryon.fetcher,
                tryon.provider,
                results,
                bucket=settings.minio_tryon_bucket,
                callback_url=tryon_callback_url(settings),
            )
            services.consumers.append(
                TryOnJobConsumer(
                    stream_clients[2],
                    name,
                    TryOnRunners.build(deps),
                    uow_factory,
                    block_ms=BLOCK_MS,
                )
            )
            services.sweeper = TryOnSweeper(uow_factory, tryon.provider, results)
        yield services
    finally:
        await pool.close()
        for client in (*stream_clients, redis):
            await client.aclose()
        await engine.dispose()
        shutdown_telemetry()  # sends buffered spans


def create_scheduler(services: WorkerServices) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=VN_TZ)
    scheduler.add_job(
        services.cleanup.run,
        CronTrigger(hour=CLEANUP_HOUR, timezone=VN_TZ),
        id="checkpoint-cleanup",
        misfire_grace_time=3600,
    )
    if services.retention is not None:
        scheduler.add_job(
            services.retention.purge_expired,
            CronTrigger(hour=RETENTION_HOUR, timezone=VN_TZ),
            id="photo-retention",
            misfire_grace_time=3600,
        )
    if services.webcam_sweep is not None:
        scheduler.add_job(
            services.webcam_sweep.run,
            IntervalTrigger(minutes=1),
            id="webcam-sweep",
            max_instances=1,
        )
    if services.sweeper is not None:
        scheduler.add_job(
            services.sweeper.run,
            IntervalTrigger(seconds=services.sweep_seconds),
            id="tryon-sweep",
            max_instances=1,
        )
    return scheduler


async def run_worker(services: WorkerServices, stop: asyncio.Event) -> None:
    """Consume until `stop`. A consumer that dies ends the worker, so it gets restarted."""
    scheduler = create_scheduler(services)
    scheduler.start()
    consumers = [asyncio.create_task(c.run()) for c in services.consumers]
    stopping = asyncio.create_task(stop.wait())
    try:
        done, _ = await asyncio.wait([stopping, *consumers], return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()  # re-raises what ended a consumer
    finally:
        stopping.cancel()
        for consumer in services.consumers:
            consumer.stop()
        await asyncio.gather(*consumers, return_exceptions=True)
        scheduler.shutdown(wait=False)


def _stop_on_signals(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            loop.add_signal_handler(name, stop.set)


async def execute(
    command: str,
    settings: Settings,
    core: CoreApiClient,
    embedder: EmbeddingProvider,
    tryon: TryOnAdapters | None = None,
    realtime: RealtimeTryOnProvider | None = None,
) -> None:
    async with worker_services(settings, core, embedder, tryon, realtime) as services:
        if command == "reindex":
            logger.info("Reindexed %d documents", await services.search.reindex_all())
        elif command == "cleanup":
            await services.cleanup.run()
        elif command == "purge":
            if services.retention is None:
                raise SystemExit("purge needs MinIO to be configured")
            await services.retention.purge_expired()
        else:
            stop = asyncio.Event()
            _stop_on_signals(stop)
            logger.info("ai-worker started")
            await run_worker(services, stop)


def _tryon_adapters(settings: Settings) -> TryOnAdapters | None:
    storage, provider = create_storage(settings), create_tryon_provider(settings)
    if storage is None or provider is None:
        return None
    return TryOnAdapters(storage, provider, create_image_fetcher(settings))


def main(
    argv: list[str] | None = None,
    *,
    core: CoreApiClient | None = None,
    embedder: EmbeddingProvider | None = None,
    tryon: TryOnAdapters | None = None,
    realtime: RealtimeTryOnProvider | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="ai-worker", description=__doc__)
    parser.add_argument("command", nargs="?", choices=COMMANDS, default="run")
    command = parser.parse_args(argv).command
    settings = Settings()
    ensure_production_ready(settings)
    configure_logging(settings.log_level)
    core = core or create_core(settings)
    embedder = embedder or create_embedder(settings)
    if core is None or embedder is None:
        logger.error("ai-worker needs CORE_API_BASE_URL and GEMINI_API_KEY")
        return 2
    tryon = tryon or _tryon_adapters(settings)
    if tryon is None:
        logger.warning("No try-on provider or MinIO: try-on jobs are not processed")
    # psycopg cannot use Windows' ProactorEventLoop (assistant plan D2).
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with suppress(KeyboardInterrupt):
        realtime = realtime or create_realtime_provider(settings, create_storage(settings))
        job = execute(command, settings, core, embedder, tryon, realtime)
        asyncio.run(job, loop_factory=loop_factory)
    return 0
