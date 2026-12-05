#!/usr/bin/env python3
"""Restore drill (B3 5-6; plan C11 section 6): a backup that was never restored is not known to
work. Fetches the newest dump from the backup store, restores it into a scratch database
`mirra_restore`, checks the rows and both Alembic versions, copies the photos of the same night
into the bucket `products-restore`, compares the counts and prints PASS or FAIL (exit 0 or 1).

Run it with core_api's environment (the MinIO SDK, asyncpg, SQLAlchemy and core_api itself):

    core_api/.venv/Scripts/python.exe -I scripts/restore_drill.py \\
        --pg-prefix "docker compose exec -T -e PGPASSWORD postgres"     # dev: no local client

Settings come from the environment, as for core-worker (BACKUP_S3_*, MINIO_*), plus:
  RESTORE_ADMIN_URL   a superuser of the cluster to restore into (drops and creates mirra_restore)
  RESTORE_SOURCE_URL  optional: the live database. The copy may have fewer rows than it (written
                      since the night of the dump), never more; the Alembic versions must match
Never point RESTORE_ADMIN_URL at production's own cluster unless it has room for a second copy.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import asyncpg
from core_api.domain.catalog import PRODUCTS_BUCKET
from core_api.workers.backup import (
    DB_PREFIX,
    PRODUCTS_PREFIX,
    S3BackupTarget,
    dump_key,
    libpq_url,
)
from minio import Minio
from minio.deleteobjects import DeleteObject
from minio.error import S3Error
from sqlalchemy.engine import make_url

RESTORE_DB = "mirra_restore"
RESTORE_BUCKET = "products-restore"
TABLES = ("core.products", "core.users", "core.orders", "ai.search_documents")
VERSION_TABLES = ("core.alembic_version", "ai.alembic_version")
DEV_ADMIN_URL = "postgresql://postgres:postgres_dev@127.0.0.1:5432/postgres"


@dataclass
class Report:
    failures: list[str] = field(default_factory=list)

    def line(self, text: str) -> None:
        print(text, flush=True)

    def check(self, ok: bool, text: str) -> None:
        self.line(f"  [{'ok' if ok else 'FAIL'}] {text}")
        if not ok:
            self.failures.append(text)


def env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return (
        default
        if value is None
        else value.strip().lower() in {"1", "true", "yes", "on"}
    )


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    env = os.environ.get
    parser.add_argument("--store-endpoint", default=env("BACKUP_S3_ENDPOINT", ""))
    parser.add_argument(
        "--store-bucket", default=env("BACKUP_S3_BUCKET", "mirra-backup")
    )
    parser.add_argument("--store-access-key", default=env("BACKUP_S3_ACCESS_KEY", ""))
    parser.add_argument(
        "--store-secure",
        action=argparse.BooleanOptionalAction,
        default=env_flag("BACKUP_S3_SECURE", True),
    )
    parser.add_argument("--store-region", default=env("BACKUP_S3_REGION", "") or None)
    parser.add_argument(
        "--minio-endpoint", default=env("MINIO_ENDPOINT", "127.0.0.1:9000")
    )
    parser.add_argument(
        "--minio-access-key", default=env("MINIO_ACCESS_KEY", "mirra_minio")
    )
    parser.add_argument(
        "--minio-secure",
        action=argparse.BooleanOptionalAction,
        default=env_flag("MINIO_SECURE", False),
    )
    parser.add_argument("--admin-url", default=env("RESTORE_ADMIN_URL", DEV_ADMIN_URL))
    parser.add_argument("--source-url", default=env("RESTORE_SOURCE_URL", ""))
    parser.add_argument("--day", default="", help="YYYY-MM-DD; default: the newest set")
    parser.add_argument(
        "--pg-prefix",
        default="",
        help="what runs pg_restore, e.g. 'docker compose exec -T -e PGPASSWORD postgres'",
    )
    args = parser.parse_args(argv)
    if not args.store_endpoint or not args.store_access_key:
        parser.error(
            "the backup store is needed: BACKUP_S3_ENDPOINT and BACKUP_S3_ACCESS_KEY"
        )
    # Secrets only from the environment, so they never appear in the shell history.
    args.store_secret_key = env("BACKUP_S3_SECRET_KEY", "")
    args.minio_secret_key = env("MINIO_SECRET_KEY", "mirra_minio_dev")
    return args


def asyncpg_url(url: str, database: str | None = None) -> str:
    """A plain postgresql:// URL (driver suffix dropped), optionally for another database."""
    plain, env = libpq_url(url)
    parsed = make_url(plain).set(password=env.get("PGPASSWORD"))
    if database:
        parsed = parsed.set(database=database)
    return parsed.render_as_string(hide_password=False)


# ----------------------------------------------------------------------------- database


async def recreate_database(admin_url: str) -> None:
    admin = await asyncpg.connect(asyncpg_url(admin_url))
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{RESTORE_DB}" WITH (FORCE)')
        await admin.execute(f'CREATE DATABASE "{RESTORE_DB}"')
    finally:
        await admin.close()
    # pg_dump -n core -n ai leaves out extensions: pgvector must exist before ai's tables.
    scratch = await asyncpg.connect(asyncpg_url(admin_url, RESTORE_DB))
    try:
        await scratch.execute("CREATE EXTENSION IF NOT EXISTS vector")
    finally:
        await scratch.close()


def pg_restore(prefix: list[str], admin_url: str, dump: Path) -> None:
    """The dump goes in on stdin, so the same call works with a client inside a container."""
    url, env = libpq_url(asyncpg_url(admin_url, RESTORE_DB))
    argv = [
        *prefix,
        "pg_restore",
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "-d",
        url,
    ]
    with dump.open("rb") as stdin:
        done = subprocess.run(
            argv,
            check=False,
            stdin=stdin,
            capture_output=True,
            text=True,
            env={**os.environ, **env},
        )
    if done.returncode:
        raise RuntimeError(
            f"pg_restore exited with {done.returncode}: {done.stderr.strip()}"
        )


async def facts(url: str) -> dict[str, object]:
    """Row counts of TABLES and the Alembic versions; a missing table is None."""
    conn = await asyncpg.connect(url)
    found: dict[str, object] = {}
    try:
        for table in TABLES:
            try:
                found[table] = await conn.fetchval(f"SELECT count(*) FROM {table}")
            except asyncpg.UndefinedTableError:
                found[table] = None
        for table in VERSION_TABLES:
            try:
                rows = await conn.fetch(f"SELECT version_num FROM {table}")
                found[table] = sorted(r["version_num"] for r in rows)
            except asyncpg.UndefinedTableError:
                found[table] = None
    finally:
        await conn.close()
    return found


async def check_database(args: argparse.Namespace, report: Report) -> None:
    restored = await facts(asyncpg_url(args.admin_url, RESTORE_DB))
    source = await facts(asyncpg_url(args.source_url)) if args.source_url else None
    for table in TABLES:
        count = restored[table]
        text = f"{table}: {count} rows"
        ok = count is not None and (table != "core.products" or count > 0)
        if source is not None:
            # The live data moved on since the night of the dump, and these tables only grow
            # (orders and accounts are never deleted): the copy may have fewer rows, never more,
            # and has some when the live table has some.
            live = source[table]
            text += f" (live now {live}, {live - count if ok else '?'} written since)"
            ok = ok and live is not None and count <= live and (count > 0 or live == 0)
        report.check(ok, text)
    for table in VERSION_TABLES:
        versions = restored[table]
        text = f"{table}: {versions}"
        ok = bool(versions) and len(versions) == 1  # type: ignore[arg-type]
        if source is not None:
            text += f" (source {source[table]})"
            ok = ok and versions == source[table]
        report.check(ok, text)


# ----------------------------------------------------------------------------- photos


def restore_photos(
    store: Minio, bucket: str, minio: Minio, day: str, report: Report
) -> None:
    prefix = f"{PRODUCTS_PREFIX}{day}/"
    if minio.bucket_exists(RESTORE_BUCKET):
        old = [
            DeleteObject(o.object_name)
            for o in minio.list_objects(RESTORE_BUCKET, recursive=True)
        ]
        errors = list(minio.remove_objects(RESTORE_BUCKET, old))
        if errors:
            raise RuntimeError(f"Could not empty {RESTORE_BUCKET}: {errors[0]}")
    else:
        minio.make_bucket(RESTORE_BUCKET)
    backed_up = list(store.list_objects(bucket, prefix=prefix, recursive=True))
    for item in backed_up:
        response = store.get_object(bucket, item.object_name)
        try:
            minio.put_object(
                RESTORE_BUCKET,
                item.object_name.removeprefix(prefix),
                response,
                length=item.size,
                content_type=response.headers.get(
                    "Content-Type", "application/octet-stream"
                ),
            )
        finally:
            response.close()
            response.release_conn()
    restored = sum(1 for _ in minio.list_objects(RESTORE_BUCKET, recursive=True))
    report.check(
        restored == len(backed_up) and restored > 0,
        f"{RESTORE_BUCKET}: {restored} objects (backup set {prefix}: {len(backed_up)})",
    )
    if minio.bucket_exists(PRODUCTS_BUCKET):
        live = sum(1 for _ in minio.list_objects(PRODUCTS_BUCKET, recursive=True))
        report.check(
            0 < restored <= live or restored == live,
            f"{PRODUCTS_BUCKET} live now: {live} objects ({live - restored} added since)",
        )


# ----------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = Report()
    store = Minio(
        args.store_endpoint,
        access_key=args.store_access_key,
        secret_key=args.store_secret_key,
        secure=args.store_secure,
        region=args.store_region,
    )
    minio = Minio(
        args.minio_endpoint,
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=args.minio_secure,
    )
    target = S3BackupTarget(store, args.store_bucket)
    days = target.days(DB_PREFIX)
    report.line(
        f"Backup store {args.store_endpoint}/{args.store_bucket}: {len(days)} dump sets"
    )
    if not days:
        report.line("RESTORE DRILL: FAIL (no dump in the store)")
        return 1
    day = args.day or days[0]
    report.line(f"Restoring {dump_key(day)} into {RESTORE_DB}")
    try:
        with tempfile.TemporaryDirectory(prefix="mirra-restore-") as tmp:
            dump = Path(tmp) / "mirra.dump"
            target.download(dump_key(day), str(dump))
            report.line(f"  downloaded {dump.stat().st_size:,} bytes")
            asyncio.run(recreate_database(args.admin_url))
            pg_restore(shlex.split(args.pg_prefix), args.admin_url, dump)
        report.line("  pg_restore finished without errors")
        asyncio.run(check_database(args, report))
        report.line(
            f"Restoring {PRODUCTS_PREFIX}{day}/ into the bucket {RESTORE_BUCKET}"
        )
        restore_photos(store, args.store_bucket, minio, day, report)
    except (
        RuntimeError,
        OSError,
        asyncpg.PostgresError,
        S3Error,
    ) as exc:  # reported as FAIL
        report.line(f"  error: {type(exc).__name__}: {exc}")
        report.failures.append(str(exc))
    verdict = (
        "PASS" if not report.failures else f"FAIL ({len(report.failures)} problems)"
    )
    report.line(f"RESTORE DRILL {day}: {verdict}")
    return 0 if not report.failures else 1


if __name__ == "__main__":
    sys.exit(main())
