"""core-worker (B3 5-2). Commands: `run` (default) sends e-mails and, every minute, settles the
VietQR orders past their payment deadline (`OrderExpiryJob`, UC29; off with
`ORDER_EXPIRY_ENABLED=false`, ADR 0026 D10); `create-admin` creates the first Admin from
ADMIN_EMAIL and ADMIN_PASSWORD; `seed [--zip PATH] [--admin-units PATH]` loads the catalog, the
default settings, and the provinces and wards (B4 8-3); `confirm-webhook URL` registers our payOS
webhook once [payOS: verify]; `set-setting KEY VALUE` changes one business setting as the Admin's
editor would, with its history row and `settings.updated` (plan C10 D2); raising
`photo.retention_days` also takes `--terms-version` (plan C9 D20). VALUE is read as JSON when
it is JSON (5, true, {"lat": 1, "lng": 2}), else as text (2026-12); quote it for text that looks
like JSON ('"2026"'). `backup [--pg-dump CMD]` runs the nightly backup once (B3 5-6); `run`
schedules it at 02:00 Asia/Ho_Chi_Minh when BACKUP_S3_ENDPOINT is set. `seed-demo` adds demo
customers, orders and reviews for the published products, up to now on every run (ADR 0038,
0052); development only, or the thesis demo server with `--demo-shop` (ADR 0047).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import socket
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from core_api.adapters.admin_units_csv import DEFAULT_ADMIN_UNITS, read_admin_units
from core_api.adapters.email import TemplateRenderer
from core_api.adapters.passwords import Argon2Hasher
from core_api.adapters.payments import PayOSGateway
from core_api.adapters.seed_archive import SeedArchive
from core_api.composition import (
    SERVICE_DIR,
    check_no_dev_values,
    check_payment_gateway,
    create_email_sender,
    create_order_service,
    create_payment_gateway,
    create_storage,
    uow_factory,
)
from core_api.core.config import Settings
from core_api.core.db import create_engine, create_sessionmaker
from core_api.core.errors import AppError
from core_api.core.jobs import RedisStreamPublisher
from core_api.core.logging import configure_logging
from core_api.core.redis import create_consumer_redis, create_redis
from core_api.core.telemetry import instrument_engine, setup_telemetry, shutdown_telemetry
from core_api.domain.admin_units import resolve
from core_api.services.bootstrap import create_first_admin
from core_api.services.demo_data import DemoDataService
from core_api.services.seed import SeedService
from core_api.services.settings import DbSettingsProvider, SettingsService
from core_api.workers.backup import TIMEZONE, BackupJob, create_backup_job
from core_api.workers.email import EmailConsumer
from core_api.workers.order_expiry import OrderExpiryJob

logger = logging.getLogger(__name__)

BLOCK_MS = 5000
COMMANDS = ("run", "create-admin", "seed", "seed-demo", "confirm-webhook", "set-setting", "backup")
EXPIRY_JOB_ID = "order-expiry"
BACKUP_JOB_ID = "backup"
# The archive lives with ai_service, which builds its fixtures from it.
DEFAULT_SEED = SERVICE_DIR.parent / "ai_service" / "data" / "seed" / "mirra-data.zip"


def create_scheduler(
    settings: Settings, expiry: OrderExpiryJob | None, backup: BackupJob | None = None
) -> AsyncIOScheduler:
    """The scheduled jobs (B3 3-3, B6 3-5): the expiry job every minute, one run at a time;
    missed runs fold into one. None of it when the job is switched off. The backup (B3 5-6) at
    02:00 Asia/Ho_Chi_Minh, when there is one (BACKUP_S3_ENDPOINT); a worker that was down at
    02:00 still runs it within the hour."""
    scheduler = AsyncIOScheduler(timezone="UTC")
    if expiry is not None and settings.order_expiry_enabled:
        scheduler.add_job(
            expiry.run,
            IntervalTrigger(minutes=1),
            id=EXPIRY_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
    if backup is not None:
        scheduler.add_job(
            backup.run,
            CronTrigger(hour=2, minute=0, timezone=TIMEZONE),
            id=BACKUP_JOB_ID,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    return scheduler


async def run_worker(settings: Settings) -> None:
    setup_telemetry(settings, "core-worker")
    check_payment_gateway(settings)
    check_no_dev_values(settings)
    backup = create_backup_job(settings)
    redis = create_consumer_redis(settings, block_ms=BLOCK_MS)
    jobs_redis = create_redis(settings)
    engine = create_engine(settings)
    instrument_engine(engine)
    consumer = EmailConsumer(
        redis,
        f"{socket.gethostname()}-{os.getpid()}",
        TemplateRenderer(),
        create_email_sender(settings),
        block_ms=BLOCK_MS,
    )
    orders, _ = create_order_service(settings, create_sessionmaker(engine), jobs_redis)
    scheduler = create_scheduler(settings, OrderExpiryJob(orders), backup)
    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            loop.add_signal_handler(name, consumer.stop)
    try:
        scheduler.start()
        logger.info(
            "core-worker started (order expiry %s, backup %s)",
            "on" if settings.order_expiry_enabled else "off",
            "02:00 Asia/Ho_Chi_Minh" if backup else "off",
        )
        await consumer.run()
    finally:
        scheduler.shutdown(wait=False)
        await redis.aclose()
        await jobs_redis.aclose()
        await engine.dispose()
        shutdown_telemetry()


async def run_backup(settings: Settings, pg_dump: str = "") -> None:
    """One backup now (B3 5-6), e.g. before a deploy (plan C11 section 5)."""
    check_no_dev_values(settings)
    job = create_backup_job(settings, pg_dump)
    if job is None:
        raise ValueError("BACKUP_S3_ENDPOINT is not set: there is no store to back up to")
    await job.run()


async def confirm_webhook(settings: Settings, webhook_url: str) -> None:
    """Tells payOS where to send its webhooks (once per deployment) [payOS: verify]."""
    if not webhook_url:
        raise ValueError("confirm-webhook needs the public URL of /api/v1/payments/payos/webhook")
    check_payment_gateway(settings)
    redis = create_redis(settings)
    try:
        gateway = create_payment_gateway(settings, redis)
        if not isinstance(gateway, PayOSGateway):
            logger.warning("PAYMENT_GATEWAY=fake: nothing to confirm")
            return
        await gateway.confirm_webhook(webhook_url)
        logger.info("payOS webhook confirmed: %s", webhook_url)
    finally:
        await redis.aclose()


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


async def seed_demo(settings: Settings, demo_shop: bool = False) -> None:
    """Invented orders and reviews never go into a real shop: they would count as revenue and
    as ratings (ADR 0038). The thesis demo server runs with ENV=prod and says so with
    `--demo-shop` (ADR 0047)."""
    if settings.env == "prod" and not demo_shop:
        raise RuntimeError(
            "seed-demo is for development only; ENV is prod (or not set). "
            "On the thesis demo server add --demo-shop (ADR 0047)"
        )
    engine = create_engine(settings)
    instrument_engine(engine)
    try:
        factory = uow_factory(create_sessionmaker(engine))
        await DemoDataService(factory, lambda: datetime.now(UTC)).seed()
    finally:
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


def setting_value(raw: str) -> Any:
    """JSON when it parses, else the text itself."""
    try:
        return json.loads(raw)
    except ValueError:
        return raw


async def set_setting(
    settings: Settings, key: str, raw: str, terms_version: str | None = None
) -> None:
    """Idempotent: the value a setting already has writes nothing. Unknown keys and invalid
    values raise AppError (exit code 2), and so does raising `photo.retention_days` without a
    newer `--terms-version` (plan C9 D20), which is then written with it."""
    engine = create_engine(settings)
    instrument_engine(engine)
    redis = create_redis(settings)
    try:
        factory = uow_factory(create_sessionmaker(engine))
        service = SettingsService(DbSettingsProvider(factory), factory, RedisStreamPublisher(redis))
        out = await service.update(key, setting_value(raw), None, terms_version)
        value = json.dumps(out.value, ensure_ascii=False)
        if out.changed:
            logger.info("Setting %s = %s (history written, settings.updated sent)", key, value)
        else:
            logger.info("Setting %s is already %s: nothing written", key, value)
    finally:
        await redis.aclose()
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="core-worker", description=__doc__)
    parser.add_argument("command", nargs="?", choices=COMMANDS, default="run")
    parser.add_argument("params", nargs="*", help="set-setting: KEY VALUE")
    parser.add_argument("--zip", type=Path, default=DEFAULT_SEED, help="archive to seed")
    parser.add_argument(
        "--admin-units", type=Path, default=DEFAULT_ADMIN_UNITS, help="provinces and wards CSV"
    )
    parser.add_argument("--url", default="", help="webhook URL for confirm-webhook")
    parser.add_argument(
        "--terms-version",
        default=None,
        help="set-setting photo.retention_days: the newer terms that raising it needs (D20)",
    )
    parser.add_argument(
        "--pg-dump",
        default="",
        help="backup: the pg_dump command line, when it is not on PATH "
        "(e.g. 'docker compose exec -T -e PGPASSWORD postgres pg_dump')",
    )
    parser.add_argument(
        "--demo-shop",
        action="store_true",
        help="seed-demo: run with ENV=prod, on the thesis demo server only (ADR 0047)",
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
                case "seed-demo":
                    asyncio.run(seed_demo(settings, args.demo_shop))
                case "confirm-webhook":
                    asyncio.run(confirm_webhook(settings, args.url))
                case "set-setting":
                    if len(args.params) != 2:
                        raise ValueError("set-setting needs KEY VALUE")
                    asyncio.run(set_setting(settings, *args.params, args.terms_version))
                case "backup":
                    asyncio.run(run_backup(settings, args.pg_dump))
    except (RuntimeError, ValueError, AppError) as exc:  # missing or wrong configuration
        logger.error("%s", exc)
        return 2
    return 0
