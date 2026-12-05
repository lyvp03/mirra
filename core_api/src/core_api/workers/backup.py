"""BackupJob (B3 5-6, B6 3-5): every night at 02:00 Asia/Ho_Chi_Minh, `pg_dump` both schemas as
the read-only role `mirra_backup` and mirror the bucket `products` to an S3-compatible store off
the VPS, keeping the 7 newest dated sets of each:

    db/YYYY-MM-DD/mirra.dump        products/YYYY-MM-DD/<object key>

The bucket `tryon` is never backed up: users' photos must be gone after 30 days (BR16), and a
copy would outlive that rule. Redis is not backed up either (B3 5-6).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shlex
import subprocess
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from minio import Minio
from minio.deleteobjects import DeleteObject
from sqlalchemy.engine import URL, make_url

from core_api.core.config import Settings
from core_api.domain.catalog import PRODUCTS_BUCKET

logger = logging.getLogger(__name__)

# Vietnam has kept UTC+7 without daylight saving since 1975; a fixed offset needs no tz database
# (the Windows venv has none, and the slim image would need tzdata for ZoneInfo).
TIMEZONE = timezone(timedelta(hours=7), "Asia/Ho_Chi_Minh")
DB_PREFIX = "db/"
PRODUCTS_PREFIX = "products/"
DUMP_NAME = "mirra.dump"
SCHEMAS = ("core", "ai")
NEVER_BACKED_UP = frozenset({"tryon"})  # BR16
DEFAULT_PG_DUMP = ("pg_dump",)
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

# (argv, extra environment, output file): runs pg_dump with its stdout in the file.
DumpRunner = Callable[[Sequence[str], Mapping[str, str], Path], Awaitable[None]]


class BackupError(RuntimeError):
    pass


class BackupTarget(ABC):
    """The store off the VPS (B6 3-5)."""

    @abstractmethod
    async def upload(self, local_path: str, key: str) -> None: ...

    @abstractmethod
    async def mirror_bucket(self, bucket: str, prefix: str) -> None:
        """Copy every object of our `bucket` to `prefix` + its key; nothing else stays there."""

    @abstractmethod
    async def prune(self, prefix: str, keep: int) -> None:
        """Keep the `keep` newest `prefix`YYYY-MM-DD/ sets; remove the older ones."""


def keep_days(days: Sequence[str], keep: int) -> tuple[list[str], list[str]]:
    """(kept, removed): the newest `keep` dated sets stay."""
    newest = sorted({day for day in days if _DAY.fullmatch(day)}, reverse=True)
    return newest[:keep], newest[keep:]


def backup_day(now: datetime) -> str:
    return now.astimezone(TIMEZONE).date().isoformat()


def dump_key(day: str) -> str:
    return f"{DB_PREFIX}{day}/{DUMP_NAME}"


def libpq_url(database_url: str) -> tuple[str, dict[str, str]]:
    """A URL for the PostgreSQL client tools and their environment: the password goes in
    PGPASSWORD, never in the arguments (which `ps` shows); a SQLAlchemy driver suffix (+asyncpg)
    is dropped."""
    url = make_url(database_url)
    plain = URL.create(
        "postgresql",
        username=url.username,
        host=url.host,
        port=url.port,
        database=url.database,
        query=url.query,
    ).render_as_string(hide_password=False)
    return plain, ({"PGPASSWORD": url.password} if url.password else {})


def pg_dump_command(database_url: str) -> tuple[list[str], dict[str, str]]:
    """The arguments after `pg_dump` and its environment."""
    url, env = libpq_url(database_url)
    args = ["-Fc"]  # custom format: compressed, and pg_restore picks what to restore
    for schema in SCHEMAS:
        args += ["-n", schema]
    return [*args, "-d", url], env


async def run_pg_dump(argv: Sequence[str], env: Mapping[str, str], out: Path) -> None:
    """A thread, not asyncio's subprocess: that needs the Proactor loop on Windows."""

    def run() -> None:
        with out.open("wb") as file:
            done = subprocess.run(
                list(argv), stdout=file, stderr=subprocess.PIPE, env={**os.environ, **env}
            )
        if done.returncode:
            message = done.stderr.decode(errors="replace").strip()[-500:]
            raise BackupError(f"pg_dump exited with {done.returncode}: {message}")

    try:
        await asyncio.to_thread(run)
    except FileNotFoundError as exc:
        raise BackupError(f"{argv[0]} not found: install postgresql-client-17") from exc


class BackupJob:
    def __init__(
        self,
        target: BackupTarget,
        database_url: str,
        *,
        keep: int = 7,
        pg_dump: Sequence[str] = DEFAULT_PG_DUMP,
        runner: DumpRunner = run_pg_dump,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        products_bucket: str = PRODUCTS_BUCKET,
    ) -> None:
        if products_bucket in NEVER_BACKED_UP:
            raise ValueError(f"The bucket {products_bucket} is never backed up (BR16)")
        if not database_url:
            raise ValueError("BACKUP_DATABASE_URL is needed (the read-only role mirra_backup)")
        self._target = target
        self._database_url = database_url
        self._keep = keep
        self._pg_dump = tuple(pg_dump)
        self._runner = runner
        self._clock = clock
        self._bucket = products_bucket

    async def run(self) -> None:
        """Dump, then photos, then pruning: a failed step raises before anything is removed."""
        day = backup_day(self._clock())
        args, env = pg_dump_command(self._database_url)
        with tempfile.TemporaryDirectory(prefix="mirra-backup-") as tmp:
            path = Path(tmp) / DUMP_NAME
            await self._runner([*self._pg_dump, *args], env, path)
            if path.stat().st_size == 0:
                raise BackupError("pg_dump wrote nothing")
            await self._target.upload(str(path), dump_key(day))
        await self._target.mirror_bucket(self._bucket, f"{PRODUCTS_PREFIX}{day}/")
        await self._target.prune(DB_PREFIX, self._keep)
        await self._target.prune(PRODUCTS_PREFIX, self._keep)
        logger.info("Backup %s done (keeping %d sets)", day, self._keep)


class S3BackupTarget(BackupTarget):
    """An S3-compatible store (Cloudflare R2, Backblaze B2, MinIO) through the MinIO SDK. `source`
    is our own MinIO, whose buckets are mirrored. The SDK is synchronous: calls run in a thread."""

    def __init__(self, store: Minio, bucket: str, source: Minio | None = None) -> None:
        self._store = store
        self._bucket = bucket
        self._source = source
        self._ready = False

    async def upload(self, local_path: str, key: str) -> None:
        def put() -> None:
            self._prepare()
            self._store.fput_object(self._bucket, key, local_path)

        await asyncio.to_thread(put)

    async def mirror_bucket(self, bucket: str, prefix: str) -> None:
        if bucket in NEVER_BACKED_UP:
            raise ValueError(f"The bucket {bucket} is never backed up (BR16)")
        if self._source is None:
            raise BackupError("No source store to mirror from")
        await asyncio.to_thread(self._mirror, self._source, bucket, prefix)

    async def prune(self, prefix: str, keep: int) -> None:
        def remove() -> list[str]:
            _, old = keep_days(self.days(prefix), keep)
            for day in old:
                self._remove_all(f"{prefix}{day}/")
            return old

        if old := await asyncio.to_thread(remove):
            logger.info("Backup: removed %s%s", prefix, ", ".join(old))

    # ----------------------------------------------------------------- also for the restore drill

    def days(self, prefix: str) -> list[str]:
        """The dated sets under `prefix`, newest first."""
        found = []
        for item in self._store.list_objects(self._bucket, prefix=prefix):
            day = item.object_name.removeprefix(prefix).rstrip("/")
            if item.is_dir and _DAY.fullmatch(day):
                found.append(day)
        return sorted(found, reverse=True)

    def keys(self, prefix: str) -> list[str]:
        return [
            item.object_name
            for item in self._store.list_objects(self._bucket, prefix=prefix, recursive=True)
        ]

    def download(self, key: str, local_path: str) -> None:
        self._store.fget_object(self._bucket, key, local_path)

    # ----------------------------------------------------------------------------------- inside

    def _mirror(self, source: Minio, bucket: str, prefix: str) -> None:
        self._prepare()
        copied = set()
        for item in source.list_objects(bucket, recursive=True):
            response = source.get_object(bucket, item.object_name)
            try:
                self._store.put_object(
                    self._bucket,
                    prefix + item.object_name,
                    response,
                    length=item.size,
                    content_type=response.headers.get("Content-Type", "application/octet-stream"),
                )
            finally:
                response.close()
                response.release_conn()
            copied.add(prefix + item.object_name)
        # A second run on the same day leaves no photo that is gone from the shop.
        self._remove([key for key in self.keys(prefix) if key not in copied])
        logger.info("Backup: %d objects of %s mirrored to %s", len(copied), bucket, prefix)

    def _remove_all(self, prefix: str) -> None:
        self._remove(self.keys(prefix))

    def _remove(self, keys: list[str]) -> None:
        if not keys:
            return
        errors = list(self._store.remove_objects(self._bucket, [DeleteObject(k) for k in keys]))
        if errors:
            raise BackupError(f"Could not remove {len(errors)} backup objects: {errors[0]}")

    def _prepare(self) -> None:
        if not self._ready:
            if not self._store.bucket_exists(self._bucket):
                self._store.make_bucket(self._bucket)
            self._ready = True


def create_backup_target(settings: Settings) -> S3BackupTarget:
    store = Minio(
        settings.backup_s3_endpoint,
        access_key=settings.backup_s3_access_key,
        secret_key=settings.backup_s3_secret_key.get_secret_value(),
        secure=settings.backup_s3_secure,
        region=settings.backup_s3_region or None,
    )
    source = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key.get_secret_value(),
        secure=settings.minio_secure,
    )
    return S3BackupTarget(store, settings.backup_s3_bucket, source)


def create_backup_job(settings: Settings, pg_dump: str = "") -> BackupJob | None:
    """None without BACKUP_S3_ENDPOINT (nothing is scheduled). `pg_dump`: another command line
    for it, e.g. `docker compose exec -T -e PGPASSWORD postgres pg_dump` on a machine without
    the client."""
    if not settings.backup_s3_endpoint:
        return None
    missing = [
        name
        for name, value in (
            ("BACKUP_DATABASE_URL", settings.backup_database_url),
            ("BACKUP_S3_BUCKET", settings.backup_s3_bucket),
            ("BACKUP_S3_ACCESS_KEY", settings.backup_s3_access_key),
            ("BACKUP_S3_SECRET_KEY", settings.backup_s3_secret_key.get_secret_value()),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(f"BACKUP_S3_ENDPOINT is set, so the backup needs {', '.join(missing)}")
    return BackupJob(
        create_backup_target(settings),
        settings.backup_database_url,
        keep=settings.backup_keep,
        pg_dump=shlex.split(pg_dump) if pg_dump else DEFAULT_PG_DUMP,
    )
