"""core-worker (B3 5-2). Commands: `run` (default) sends e-mails; `create-admin` creates the
first Admin from ADMIN_EMAIL and ADMIN_PASSWORD; `seed [--zip PATH] [--admin-units PATH]` loads
the catalog, the default settings, and the provinces and wards (B4 8-3). Scheduled jobs arrive
with orders.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
from contextlib import suppress
from pathlib import Path

from core_api.adapters.admin_units_csv import DEFAULT_ADMIN_UNITS, read_admin_units
from core_api.adapters.email import TemplateRenderer
from core_api.adapters.passwords import Argon2Hasher
from core_api.adapters.seed_archive import SeedArchive
from core_api.composition import SERVICE_DIR, create_email_sender, create_storage, uow_factory
from core_api.core.config import Settings
from core_api.core.db import create_engine, create_sessionmaker
from core_api.core.jobs import RedisStreamPublisher
from core_api.core.logging import configure_logging
from core_api.core.redis import create_consumer_redis, create_redis
from core_api.core.telemetry import instrument_engine, setup_telemetry, shutdown_telemetry
from core_api.domain.admin_units import resolve
from core_api.services.bootstrap import create_first_admin
from core_api.services.seed import SeedService
from core_api.workers.email import EmailConsumer

logger = logging.getLogger(__name__)

BLOCK_MS = 5000
COMMANDS = ("run", "create-admin", "seed")
# The archive lives with ai_service, which builds its fixtures from it.
DEFAULT_SEED = SERVICE_DIR.parent / "ai_service" / "data" / "seed" / "mirra-data.zip"


async def run_worker(settings: Settings) -> None:
    setup_telemetry(settings, "core-worker")
    redis = create_consumer_redis(settings, block_ms=BLOCK_MS)
    consumer = EmailConsumer(
        redis,
        f"{socket.gethostname()}-{os.getpid()}",
        TemplateRenderer(),
        create_email_sender(settings),
        block_ms=BLOCK_MS,
    )
    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            loop.add_signal_handler(name, consumer.stop)
    try:
        logger.info("core-worker started")
        await consumer.run()
    finally:
        await redis.aclose()
        shutdown_telemetry()


async def create_admin(settings: Settings) -> None:
    engine = create_engine(settings)
    instrument_engine(engine)
    try:
        created = await create_first_admin(
            uow_factory(create_sessionmaker(engine)),
            Argon2Hasher(),
            settings.admin_email,
            settings.admin_password.get_secret_value(),
            settings.admin_full_name,
        )
        logger.info("Admin account %s", "created" if created else "left unchanged")
    finally:
        await engine.dispose()


async def seed(settings: Settings, archive: Path, admin_units: Path = DEFAULT_ADMIN_UNITS) -> None:
    catalog = SeedArchive(archive).read()  # all checked before anything is touched
    units = resolve(read_admin_units(admin_units))
    engine = create_engine(settings)
    instrument_engine(engine)
    redis = create_redis(settings)
    try:
        factory = uow_factory(create_sessionmaker(engine))
        service = SeedService(factory, create_storage(settings), RedisStreamPublisher(redis))
        await service.seed(catalog)
        await service.seed_admin_units(units)
    finally:
        await redis.aclose()
        await engine.dispose()


async def load_admin_units(settings: Settings, path: Path) -> None:
    """Only the provinces and wards: needs neither storage nor the archive."""
    units = resolve(read_admin_units(path))  # checked before connecting
    engine = create_engine(settings)
    instrument_engine(engine)
    redis = create_redis(settings)
    try:
        factory = uow_factory(create_sessionmaker(engine))
        service = SeedService(factory, create_storage(settings), RedisStreamPublisher(redis))
        await service.seed_admin_units(units)
    finally:
        await redis.aclose()
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="core-worker", description=__doc__)
    parser.add_argument("command", nargs="?", choices=COMMANDS, default="run")
    parser.add_argument("--zip", type=Path, default=DEFAULT_SEED, help="archive to seed")
    parser.add_argument(
        "--admin-units", type=Path, default=DEFAULT_ADMIN_UNITS, help="provinces and wards CSV"
    )
    args = parser.parse_args(argv)
    settings = Settings()
    configure_logging(settings.log_level)
    try:
        with suppress(KeyboardInterrupt):
            match args.command:
                case "run":
                    asyncio.run(run_worker(settings))
                case "create-admin":
                    asyncio.run(create_admin(settings))
                case "seed":
                    asyncio.run(seed(settings, args.zip, args.admin_units))
    except (RuntimeError, ValueError) as exc:  # missing or wrong configuration
        logger.error("%s", exc)
        return 2
    return 0
