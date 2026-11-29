"""ai-worker (B3 5-2): index sync, settings refresh and the nightly jobs.

Commands: `run` (default), `reindex` (rebuild every search document, B5 6-2) and `cleanup` (the
checkpoint job once).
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
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_settings import CoreSettingsProvider
from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.composition import create_core, create_cost_recorder, create_embedder
from ai_service.core.checkpoint import create_checkpoint_pool, ensure_compatible_loop
from ai_service.core.config import Settings
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.logging import configure_logging
from ai_service.core.redis import create_consumer_redis, create_redis
from ai_service.core.streams import StreamConsumer
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.chat import VN_TZ
from ai_service.services.search_index import SearchIndexService
from ai_service.workers.checkpoint_cleanup import CheckpointCleanupJob
from ai_service.workers.index_sync import IndexSyncConsumer
from ai_service.workers.settings_sync import SettingsConsumer

logger = logging.getLogger(__name__)

BLOCK_MS = 5000
CLEANUP_HOUR = 3  # Vietnam time, when nobody chats
COMMANDS = ("run", "reindex", "cleanup")


@dataclass
class WorkerServices:
    search: SearchIndexService
    cleanup: CheckpointCleanupJob
    consumers: list[StreamConsumer]


@asynccontextmanager
async def worker_services(
    settings: Settings, core: CoreApiClient, embedder: EmbeddingProvider
) -> AsyncIterator[WorkerServices]:
    ensure_compatible_loop()
    engine = create_engine(settings)
    sessionmaker = create_sessionmaker(engine)
    redis = create_redis(settings)
    stream_clients = [create_consumer_redis(settings, block_ms=BLOCK_MS) for _ in range(2)]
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
        yield WorkerServices(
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
        )
    finally:
        await pool.close()
        for client in (*stream_clients, redis):
            await client.aclose()
        await engine.dispose()


def create_scheduler(services: WorkerServices) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=VN_TZ)
    scheduler.add_job(
        services.cleanup.run,
        CronTrigger(hour=CLEANUP_HOUR, timezone=VN_TZ),
        id="checkpoint-cleanup",
        misfire_grace_time=3600,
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
    command: str, settings: Settings, core: CoreApiClient, embedder: EmbeddingProvider
) -> None:
    async with worker_services(settings, core, embedder) as services:
        if command == "reindex":
            logger.info("Reindexed %d documents", await services.search.reindex_all())
        elif command == "cleanup":
            await services.cleanup.run()
        else:
            stop = asyncio.Event()
            _stop_on_signals(stop)
            logger.info("ai-worker started")
            await run_worker(services, stop)


def main(
    argv: list[str] | None = None,
    *,
    core: CoreApiClient | None = None,
    embedder: EmbeddingProvider | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="ai-worker", description=__doc__)
    parser.add_argument("command", nargs="?", choices=COMMANDS, default="run")
    command = parser.parse_args(argv).command
    settings = Settings()
    configure_logging(settings.log_level)
    core = core or create_core(settings)
    embedder = embedder or create_embedder(settings)
    if core is None or embedder is None:
        logger.error("ai-worker needs CORE_API_BASE_URL and GEMINI_API_KEY")
        return 2
    # psycopg cannot use Windows' ProactorEventLoop (assistant plan D2).
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with suppress(KeyboardInterrupt):
        asyncio.run(execute(command, settings, core, embedder), loop_factory=loop_factory)
    return 0
