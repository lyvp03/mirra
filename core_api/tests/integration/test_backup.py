"""BackupJob against the local MinIO, with a second bucket as the store off the VPS, and pg_dump
of the test database as the read-only role `mirra_backup` (docker/postgres/init-backup.sh).

pg_dump 17 runs from PATH, or else inside the compose `postgres` container; only the dump test
is skipped when neither is there."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from minio import Minio
from sqlalchemy import make_url
from tests.conftest import TEST_DATABASE_URL, build_settings

from core_api.composition import create_storage
from core_api.core.storage import MinioStorage
from core_api.workers.backup import (
    TIMEZONE,
    BackupJob,
    S3BackupTarget,
    create_backup_target,
    dump_key,
)

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[3]
COMPOSE = REPO / "docker-compose.yml"
TEST_BACKUP_DATABASE_URL = os.environ.get(
    "TEST_BACKUP_DATABASE_URL",
    # init-backup.sh creates the role with this password, whatever password mirra_core has.
    make_url(TEST_DATABASE_URL)
    .set(username="mirra_backup", password="mirra_backup_dev")
    .render_as_string(hide_password=False),
)


def _major(tool: str) -> int:
    out = subprocess.run([tool, "--version"], capture_output=True, text=True).stdout
    found = re.search(r"(\d+)\.", out)
    return int(found.group(1)) if found else 0


def pg_client(tool: str) -> list[str] | None:
    """The command line of a PostgreSQL 17 client tool, or None."""
    if shutil.which(tool) and _major(tool) >= 17:
        return [tool]
    if shutil.which("docker") and COMPOSE.is_file():
        compose = ["docker", "compose", "-f", str(COMPOSE)]
        running = subprocess.run([*compose, "ps", "-q", "postgres"], capture_output=True)
        if running.returncode == 0 and running.stdout.strip():
            # `-e PGPASSWORD` without a value passes the variable on from this process.
            return [*compose, "exec", "-T", "-e", "PGPASSWORD", "postgres", tool]
    return None


@pytest.fixture
def stores() -> Iterator[tuple[MinioStorage, str, S3BackupTarget, Minio, str]]:
    """(our storage, a products-like bucket, the target, the off-site client, its bucket)."""
    suffix = uuid.uuid4().hex[:10]
    products, offsite = f"test-products-{suffix}", f"test-offsite-{suffix}"
    settings = build_settings(
        backup_s3_endpoint=build_settings().minio_endpoint,
        backup_s3_access_key=build_settings().minio_access_key,
        backup_s3_secret_key=build_settings().minio_secret_key.get_secret_value(),
        backup_s3_secure=False,
        backup_s3_bucket=offsite,
    )
    storage = create_storage(settings, public_buckets=())
    target = create_backup_target(settings)
    client = Minio(
        settings.backup_s3_endpoint,
        access_key=settings.backup_s3_access_key,
        secret_key=settings.backup_s3_secret_key.get_secret_value(),
        secure=False,
    )
    try:
        yield storage, products, target, client, offsite
    finally:
        storage.drop_bucket(products)
        storage.drop_bucket(offsite)


def list_dump(pg_restore: list[str], path: Path) -> str:
    """`pg_restore --list` of a dump (read from stdin, so it works inside the container too)."""
    with path.open("rb") as dump:
        return subprocess.run(
            [*pg_restore, "--list"], stdin=dump, capture_output=True, text=True, check=True
        ).stdout


def night(day: int) -> datetime:
    return datetime(2026, 12, day, 2, 0, tzinfo=TIMEZONE)


async def fake_dump(argv, env, out: Path) -> None:
    out.write_bytes(b"PGDMP fake")  # noqa: ASYNC240 - a few bytes in a test


async def test_photos_are_mirrored_and_seven_dated_sets_kept(stores) -> None:
    storage, products, target, client, offsite = stores
    await storage.put(products, "fleur-top/kem 1.webp", b"photo-1", "image/webp")
    await storage.put(products, "vay/2.jpg", b"photo-2", "image/jpeg")

    for day in range(1, 10):
        clock = night(day)
        job = BackupJob(
            target,
            TEST_BACKUP_DATABASE_URL,
            runner=fake_dump,
            products_bucket=products,
            clock=lambda clock=clock: clock,
        )
        await job.run()

    assert target.days("db/") == [f"2026-12-{d:02d}" for d in range(9, 2, -1)]
    assert target.days("products/") == target.days("db/")
    latest = client.get_object(offsite, "products/2026-12-09/fleur-top/kem 1.webp")
    try:
        assert latest.read() == b"photo-1"
        assert latest.headers["Content-Type"] == "image/webp"
    finally:
        latest.close()
        latest.release_conn()
    assert client.stat_object(offsite, dump_key("2026-12-09")).size == len(b"PGDMP fake")


async def test_a_second_run_on_the_same_day_drops_photos_gone_from_the_shop(stores) -> None:
    storage, products, target, _, _ = stores
    await storage.put(products, "a.webp", b"a", "image/webp")
    await storage.put(products, "b.webp", b"b", "image/webp")
    job = BackupJob(
        target,
        TEST_BACKUP_DATABASE_URL,
        runner=fake_dump,
        products_bucket=products,
        clock=lambda: night(5),
    )
    await job.run()

    await storage.delete(products, "b.webp")
    await job.run()

    assert target.keys("products/2026-12-05/") == ["products/2026-12-05/a.webp"]


async def test_the_dump_holds_both_schemas_and_is_made_by_the_read_only_role(
    stores, tmp_path, migrated_db
) -> None:
    storage, products, target, client, offsite = stores
    await storage.put(products, "a.webp", b"a", "image/webp")
    pg_dump, pg_restore = pg_client("pg_dump"), pg_client("pg_restore")
    if pg_dump is None or pg_restore is None:
        pytest.skip("No pg_dump 17: neither on PATH nor in the compose postgres container")
    job = BackupJob(
        target,
        TEST_BACKUP_DATABASE_URL,
        pg_dump=pg_dump,
        products_bucket=products,
        clock=lambda: night(5),
    )

    await job.run()  # fails here without the role: run docker/postgres/init-backup.sh

    local = tmp_path / "mirra.dump"
    client.fget_object(offsite, dump_key("2026-12-05"), str(local))
    assert local.read_bytes()[:5] == b"PGDMP"
    listing = list_dump(pg_restore, local)
    assert re.search(r"SCHEMA - core ", listing) and re.search(r"SCHEMA - ai ", listing)
    assert re.search(r"TABLE DATA core products ", listing)
    assert re.search(r"TABLE DATA ai search_documents ", listing)
    assert not re.search(r"SCHEMA - public ", listing)
