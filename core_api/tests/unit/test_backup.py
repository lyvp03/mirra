"""BackupJob (B3 5-6, B6 3-5) with a fake store: names, the 7 kept sets, `tryon` never copied,
and the pg_dump command line. No database, no object store."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.conftest import build_settings

from core_api.workers.app import BACKUP_JOB_ID, create_scheduler, main
from core_api.workers.backup import (
    TIMEZONE,
    BackupError,
    BackupJob,
    BackupTarget,
    S3BackupTarget,
    backup_day,
    create_backup_job,
    keep_days,
    pg_dump_command,
    run_pg_dump,
)

URL = "postgresql+asyncpg://mirra_backup:s3cr%40t@postgres:5432/mirra"


class FakeTarget(BackupTarget):
    """Remembers what was stored, as a store under one bucket would."""

    def __init__(self, products: Mapping[str, bytes] | None = None) -> None:
        self.objects: dict[str, bytes] = {}
        self.buckets = {"products": dict(products or {"ao/1.webp": b"a"}), "tryon": {"p.jpg": b"x"}}
        self.calls: list[str] = []

    async def upload(self, local_path: str, key: str) -> None:
        self.calls.append(f"upload {key}")
        self.objects[key] = await asyncio.to_thread(Path(local_path).read_bytes)

    async def mirror_bucket(self, bucket: str, prefix: str) -> None:
        self.calls.append(f"mirror {bucket} {prefix}")
        for name, data in self.buckets[bucket].items():
            self.objects[prefix + name] = data

    async def prune(self, prefix: str, keep: int) -> None:
        self.calls.append(f"prune {prefix} {keep}")
        days = {
            key.removeprefix(prefix).split("/")[0] for key in self.objects if key.startswith(prefix)
        }
        _, old = keep_days(list(days), keep)
        for key in [k for k in self.objects if any(k.startswith(f"{prefix}{d}/") for d in old)]:
            del self.objects[key]


class Dumps:
    """Stands in for pg_dump: records the command and writes a dump."""

    def __init__(self, content: bytes = b"PGDMP-fake") -> None:
        self.content = content
        self.runs: list[tuple[list[str], dict[str, str]]] = []

    async def __call__(self, argv: Sequence[str], env: Mapping[str, str], out: Path) -> None:
        self.runs.append((list(argv), dict(env)))
        await asyncio.to_thread(out.write_bytes, self.content)


def job(target: BackupTarget, dumps: Dumps, now: datetime, **kwargs) -> BackupJob:
    return BackupJob(target, URL, runner=dumps, clock=lambda: now, **kwargs)


# ------------------------------------------------------------------------------- pg_dump


def test_the_dump_covers_both_schemas_as_the_backup_role_without_the_password_in_argv() -> None:
    args, env = pg_dump_command(URL)

    assert args == [
        "-Fc",
        "-n",
        "core",
        "-n",
        "ai",
        "-d",
        "postgresql://mirra_backup@postgres:5432/mirra",
    ]
    assert env == {"PGPASSWORD": "s3cr@t"}
    assert all("s3cr" not in arg for arg in args)


def test_a_url_without_password_relies_on_pgpass() -> None:
    _, env = pg_dump_command("postgresql://mirra_backup@db/mirra?sslmode=require")

    assert env == {}
    assert pg_dump_command("postgresql://mirra_backup@db/mirra?sslmode=require")[0][-1] == (
        "postgresql://mirra_backup@db/mirra?sslmode=require"
    )


async def test_the_command_prefix_is_kept_for_a_client_in_a_container() -> None:
    dumps = Dumps()
    prefix = ["docker", "compose", "exec", "-T", "-e", "PGPASSWORD", "postgres", "pg_dump"]

    await job(FakeTarget(), dumps, datetime(2026, 12, 5, tzinfo=UTC), pg_dump=prefix).run()

    argv, env = dumps.runs[0]
    assert argv[: len(prefix)] == prefix and argv[len(prefix) :] == pg_dump_command(URL)[0]
    assert env == {"PGPASSWORD": "s3cr@t"}


async def test_a_failing_pg_dump_raises_with_its_message(tmp_path) -> None:
    script = "import sys; sys.stderr.write('FATAL: no pg_hba entry'); sys.exit(3)"
    argv = [sys.executable, "-c", script]

    with pytest.raises(BackupError, match="pg_dump exited with 3: FATAL: no pg_hba entry"):
        await run_pg_dump(argv, {"PGPASSWORD": "x"}, tmp_path / "out.dump")


async def test_pg_dump_gets_the_password_from_the_environment(tmp_path) -> None:
    out = tmp_path / "out.dump"
    argv = [sys.executable, "-c", "import os, sys; sys.stdout.write(os.environ['PGPASSWORD'])"]

    await run_pg_dump(argv, {"PGPASSWORD": "from-env"}, out)

    assert out.read_bytes() == b"from-env"


async def test_a_missing_pg_dump_says_what_to_install(tmp_path) -> None:
    with pytest.raises(BackupError, match="postgresql-client-17"):
        await run_pg_dump(["pg_dump-not-installed-here"], {}, tmp_path / "out.dump")


# ------------------------------------------------------------------------------- naming


async def test_one_run_stores_the_dump_and_the_photos_under_the_day_in_vietnam() -> None:
    target, dumps = FakeTarget(), Dumps()
    # 19:30 UTC on Dec 4 is 02:30 on Dec 5 in Ho Chi Minh City.
    now = datetime(2026, 12, 4, 19, 30, tzinfo=UTC)

    await job(target, dumps, now).run()

    assert target.objects == {
        "db/2026-12-05/mirra.dump": b"PGDMP-fake",
        "products/2026-12-05/ao/1.webp": b"a",
    }
    assert target.calls == [
        "upload db/2026-12-05/mirra.dump",
        "mirror products products/2026-12-05/",
        "prune db/ 7",
        "prune products/ 7",
    ]


def test_the_day_is_the_one_in_asia_ho_chi_minh() -> None:
    assert backup_day(datetime(2026, 12, 4, 16, 59, tzinfo=UTC)) == "2026-12-04"
    assert backup_day(datetime(2026, 12, 4, 17, 0, tzinfo=UTC)) == "2026-12-05"
    assert TIMEZONE.utcoffset(None).total_seconds() == 7 * 3600


# ------------------------------------------------------------------------------- keep 7


async def test_ten_nights_leave_the_seven_newest_sets_of_each_kind() -> None:
    target = FakeTarget()
    for day in range(1, 11):
        await job(target, Dumps(), datetime(2026, 12, day, 0, 0, tzinfo=TIMEZONE)).run()

    dumps = sorted(k for k in target.objects if k.startswith("db/"))
    photos = sorted(k for k in target.objects if k.startswith("products/"))
    assert dumps == [f"db/2026-12-{d:02d}/mirra.dump" for d in range(4, 11)]
    assert photos == [f"products/2026-12-{d:02d}/ao/1.webp" for d in range(4, 11)]


def test_keep_days_ignores_what_is_not_a_dated_set() -> None:
    kept, removed = keep_days(["2026-12-01", "notes", "2026-12-03", "2026-12-02", "2026-12-03"], 2)

    assert kept == ["2026-12-03", "2026-12-02"]
    assert removed == ["2026-12-01"]


async def test_a_failed_dump_uploads_and_prunes_nothing() -> None:
    target = FakeTarget()

    async def broken(argv, env, out: Path) -> None:
        raise BackupError("pg_dump exited with 1: connection refused")

    with pytest.raises(BackupError, match="connection refused"):
        await BackupJob(target, URL, runner=broken).run()
    assert target.calls == []


async def test_an_empty_dump_is_an_error() -> None:
    target = FakeTarget()

    with pytest.raises(BackupError, match="wrote nothing"):
        await job(target, Dumps(b""), datetime(2026, 12, 5, tzinfo=UTC)).run()
    assert target.calls == []


# ------------------------------------------------------------------------------- tryon (BR16)


async def test_tryon_is_never_copied() -> None:
    target = FakeTarget()

    await job(target, Dumps(), datetime(2026, 12, 5, tzinfo=UTC)).run()

    assert not any("tryon" in call for call in target.calls)
    assert not any(key.endswith("p.jpg") for key in target.objects)


def test_a_job_for_the_tryon_bucket_cannot_be_made() -> None:
    with pytest.raises(ValueError, match="tryon is never backed up"):
        BackupJob(FakeTarget(), URL, products_bucket="tryon")


async def test_the_s3_target_refuses_to_mirror_tryon() -> None:
    target = S3BackupTarget(store=None, bucket="b", source=None)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="BR16"):
        await target.mirror_bucket("tryon", "tryon/2026-12-05/")


# ------------------------------------------------------------------------------- configuration


def test_without_an_endpoint_nothing_is_scheduled() -> None:
    settings = build_settings(backup_database_url=URL)

    assert create_backup_job(settings) is None
    assert create_scheduler(settings, None, None).get_job(BACKUP_JOB_ID) is None


def test_an_endpoint_needs_the_rest_of_the_settings() -> None:
    settings = build_settings(backup_s3_endpoint="r2.example", backup_s3_access_key="id")

    with pytest.raises(RuntimeError, match="BACKUP_DATABASE_URL, BACKUP_S3_SECRET_KEY"):
        create_backup_job(settings)


def test_the_backup_runs_at_two_in_the_morning_in_vietnam() -> None:
    settings = build_settings(
        backup_s3_endpoint="r2.example",
        backup_s3_access_key="id",
        backup_s3_secret_key="secret",
        backup_database_url=URL,
        order_expiry_enabled=False,
    )
    backup = create_backup_job(settings)
    assert backup is not None

    scheduler = create_scheduler(settings, None, backup)

    job_ = scheduler.get_job(BACKUP_JOB_ID)
    assert job_ is not None and job_.max_instances == 1 and job_.coalesce is True
    after = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    fire = job_.trigger.get_next_fire_time(None, after)
    assert fire.astimezone(TIMEZONE).replace(tzinfo=None) == datetime(2026, 12, 6, 2, 0)
    assert fire.astimezone(UTC) == datetime(2026, 12, 5, 19, 0, tzinfo=UTC)


def test_the_settings_keep_seven_sets_by_default() -> None:
    settings = build_settings()

    assert settings.backup_keep == 7
    assert settings.backup_s3_secure is True


def test_the_backup_command_without_a_store_exits_with_2(monkeypatch) -> None:
    for name in ("BACKUP_S3_ENDPOINT", "ENV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.chdir(Path(__file__).parent)  # no .env here

    assert main(["backup"]) == 2
