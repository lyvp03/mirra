#!/usr/bin/env python3
"""Runs ai_service's contract tests against a real core (roadmap C3; section 5 of
docs/plans/c3-agent-on-core.md).

Migrates core, loads the seed archive, gives the rows the fake core's fixtures treat specially the
same state (a hidden product, try-on switched off, sold-out variants, an inactive FAQ), adds the
fixture users (same ids, e-mails and roles, one throwaway password), their carts (roadmap C4,
docs/plans/c4-profile-addresses-cart.md section 6) and their orders (roadmap C5,
docs/plans/c5-checkout-orders.md section 6; by SQL, stock untouched) plus the orders the staff
cases change (roadmap C7, reset on every run), starts core-api with a throwaway service key and
ai_service (the dev app) on that core with the same key (roadmap C9: the report asks ai for its
usage figures), and runs `pytest -m contract` in ai_service against them; the cart, order and
staff cases sign those users in. It fails if no case passed against the real core.

Needs `docker compose up -d`, `uv sync` in both services and the dev key pair (scripts/dev_keys.py:
core signs the users' tokens). Throwaway data only: Postgres database
`mirra_test` (every table of schema `core` is TRUNCATED) and Redis database 13 (FLUSHED). The seed
uploads the product photos to the dev MinIO bucket `products` (same keys, same bytes). Nothing
leaves this machine. Do not run it beside scripts/e2e_identity.py or core_api's tests, which use
the same database.

Run from the repo root:
    uv run --offline --no-sync --project core_api python scripts/contract_core.py [--port 8010]

Prints one line per check, then pytest's output; exits 1 if any check fails. Logs of a failed run
are kept, in the folder printed at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

import asyncpg
import httpx
import redis
from e2e_identity import (
    AI_DATABASE_URL,
    AI_DIR,
    CORE_DATABASE_URL,
    CORE_DIR,
    PRIVATE_KEY,
    REDIS_URL,
    Abort,
    Report,
    Service,
    check_services,
    child_env,
    interpreter,
    migrate,
    port_in_use,
    run_command,
    wait_healthy,
    wait_until,
)

SEED_ZIP = AI_DIR / "data" / "seed" / "mirra-data.zip"
FIXTURES_DIR = AI_DIR / "src" / "ai_service" / "eval" / "fixtures"
DEFAULT_PORT = 8010  # not 8000: a dev core may be running there
DEFAULT_AI_PORT = 8011  # ai_service beside it (roadmap C9: core calls its usage API)
PASSWORD_VAR = "CONTRACT_USER_PASSWORD"  # as ai_service/tests/contract/targets.py
SEED_TIMEOUT_SECONDS = 600  # a few hundred photos go to the object store


@dataclass(frozen=True)
class SpecialRows:
    """One change that makes core's seeded rows match the fixtures."""

    name: str
    statement: str  # takes the ids as $1
    ids: tuple[str, ...]


def special_rows(fixtures_dir: Path = FIXTURES_DIR) -> list[SpecialRows]:
    """Read from the fixtures, whose ids core's seed gives its rows too."""

    def load(name: str) -> dict:
        return json.loads((fixtures_dir / name).read_text(encoding="utf-8"))

    catalog, faqs = load("catalog.json"), load("faqs.json")["faqs"]
    products = catalog["products"]
    accessories = {c["slug"] for c in catalog["categories"] if c["slot"] == "ACCESSORY"}
    return [
        SpecialRows(
            "hidden products",
            "UPDATE core.products SET status = 'HIDDEN' WHERE id = ANY($1::uuid[])",
            tuple(p["id"] for p in products if p["status"] == "HIDDEN"),
        ),
        SpecialRows(
            "try-on switched off",  # the seed leaves it off for accessories by itself
            "UPDATE core.products SET try_on_enabled = false WHERE id = ANY($1::uuid[])",
            tuple(
                p["id"]
                for p in products
                if not p["try_on_enabled"] and p["category"] not in accessories
            ),
        ),
        SpecialRows(
            "sold-out variants",
            "UPDATE core.product_variants SET stock = 0 WHERE id = ANY($1::uuid[])",
            tuple(v["id"] for p in products for v in p["variants"] if v["stock"] == 0),
        ),
        SpecialRows(
            "inactive FAQs",
            "UPDATE core.faqs SET active = false WHERE id = ANY($1::uuid[])",
            tuple(f["id"] for f in faqs if not f["active"]),
        ),
    ]


@dataclass(frozen=True)
class FixtureUser:
    id: str
    email: str
    full_name: str
    phone: str | None
    role: str


def _load(fixtures_dir: Path, name: str) -> dict:
    return json.loads((fixtures_dir / name).read_text(encoding="utf-8"))


def fixture_users(fixtures_dir: Path = FIXTURES_DIR) -> list[FixtureUser]:
    """The users of the fake core; the contract cases sign in as them on the real one."""
    return [
        FixtureUser(u["id"], u["email"], u["full_name"], u.get("phone"), u["role"])
        for u in _load(fixtures_dir, "users.json")["users"]
    ]


def fixture_cart_lines(fixtures_dir: Path = FIXTURES_DIR) -> list[tuple[str, str, int]]:
    """(user id, variant id, quantity) of every line of the fixture carts."""
    carts = _load(fixtures_dir, "orders.json")["carts"]
    return [
        (user_id, line["variant_id"], line["quantity"])
        for user_id, lines in carts.items()
        for line in lines
    ]


def fixture_orders(fixtures_dir: Path = FIXTURES_DIR) -> list[dict]:
    """The orders of the fake core (ids, codes, lines, history, payment), which the C5 contract
    cases read on the real one too."""
    return _load(fixtures_dir, "orders.json")["orders"]


def mutable_fixture_orders(fixtures_dir: Path = FIXTURES_DIR) -> list[dict]:
    """The orders the C7 staff cases change (ai_service/tests/contract/test_staff.py); the fake
    core does not load them, the cases add them to it."""
    return _load(fixtures_dir, "mutable_orders.json")["orders"]


def _instant(iso: str | None) -> datetime | None:
    return None if iso is None else datetime.fromisoformat(iso)


def _guest_token_hash(code: str) -> str:
    """B4 `orders.guest_token_hash` (CHECK: a guest order has one). Nobody holds the token behind
    it: guest access through `X-Order-Token` is core's own test (plan c5 section 9)."""
    return hashlib.sha256(f"contract-fixture:{code}".encode()).hexdigest()


def _order_rows(order: dict) -> tuple[tuple, list[tuple], list[tuple], tuple]:
    """The rows of core.orders, order_items, order_status_history and payments for one fixture
    order (B4 4.11-4.14; migration 0008). A history row's `actor_id` is its staff actor, else
    NULL (the buyer or the system)."""
    guest = order["user_id"] is None
    history = order["history"]
    order_row = (
        order["id"],
        _instant(order["created_at"]),
        order["code"],
        order["user_id"],
        order["email"] if guest else None,
        _guest_token_hash(order["code"]) if guest else None,
        order["receiver_name"],
        order["receiver_phone"],
        order["ward_code"],
        order["street"],
        order["shipping_fee"],
        order["status"],
        order["tracking_no"],
        _instant(history[-1]["created_at"]),  # updated_at: the last status change
    )
    items = [
        (
            order["id"],
            i["variant_id"],
            i["product_name"],
            i["color"],
            i["size"],
            i["unit_price"],
            i["quantity"],
        )
        for i in order["items"]
    ]
    rows = [
        (
            order["id"],
            _instant(h["created_at"]),
            h["status"],
            h["actor"]["id"] if h.get("actor") else None,  # staff rows; buyer/system: NULL
            h["note"],
        )
        for h in history
    ]
    payment = order["payment"]
    payment_row = (
        payment["id"],
        order["id"],
        payment["method"],
        payment["status"],
        payment["amount"],
        payment["gateway_ref"],
        payment["txn_id"],
        _instant(payment["paid_at"]),
        payment["refund_txn_ref"],
        _instant(payment["refunded_at"]),
    )
    return order_row, items, rows, payment_row


def passed_real_cases(junit_xml: Path) -> int:
    """Test cases of a pytest JUnit report that asked the real core and passed."""
    passed = 0
    for case in ElementTree.parse(junit_xml).iter("testcase"):
        real = any(
            p.get("name") == "contract_target" and p.get("value") == "real"
            for p in case.iter("property")
        )
        if real and not any(case.find(tag) is not None for tag in ("failure", "error", "skipped")):
            passed += 1
    return passed


# --------------------------------------------------------------------------- set-up


def core_env(service_key: str, ai_url: str) -> dict[str, str]:
    return child_env(
        DATABASE_URL=CORE_DATABASE_URL,
        INTERNAL_SERVICE_KEY=service_key,
        # Core calls ai_service's /internal/v1/usage/summary for the report (plan c9 D19): one
        # throwaway key serves both directions in this run.
        AI_SERVICE_URL=ai_url,
        AI_SERVICE_KEY=service_key,
        JWT_PRIVATE_KEY_PATH=str(PRIVATE_KEY),  # the cart cases sign the fixture users in
        JWT_PREVIOUS_PUBLIC_KEY_PATHS="[]",
        RATE_LIMIT_PER_MINUTE="0",  # limits are core's own tests
        # ADR 0026 D10: the expiry job would cancel fixture order 2611030001 (VietQR, still
        # AWAITING_PAYMENT) on its first tick, so it is off for every process this script starts
        # (core only: the seed is a one-shot command and no worker runs here). The gateway is
        # the deterministic fake (ADR 0026 D1); no payOS keys exist on this machine.
        ORDER_EXPIRY_ENABLED="false",
        PAYMENT_GATEWAY="fake",
        MINIO_ENDPOINT="127.0.0.1:9000",
        MINIO_PUBLIC_ENDPOINT="",
        MINIO_ACCESS_KEY="mirra_minio",
        MINIO_SECRET_KEY="mirra_minio_dev",
        MINIO_SECURE="false",
        SMTP_HOST="",
        SMTP_USER="",
        SMTP_PASSWORD="",
        ADMIN_EMAIL="",
        ADMIN_PASSWORD="",
    )


def ai_env(service_key: str, core_url: str, port: int) -> dict[str, str]:
    """ai_service (the dev app: configured providers or the fakes) on the real core of this run,
    accepting core's calls with the same throwaway key, so CON-25 and CON-26 see the two services
    talk to each other instead of a stand-in."""
    return child_env(
        DATABASE_URL=AI_DATABASE_URL,
        REDIS_URL=REDIS_URL,
        JWKS_URL=f"{core_url}/.well-known/jwks.json",
        JWT_ISSUER="mirra-core",
        JWT_AUDIENCE="mirra-ai",
        CORE_API_BASE_URL=core_url,
        CORE_SERVICE_KEY=service_key,
        INTERNAL_SERVICE_KEY=service_key,
        MINIO_ENDPOINT="127.0.0.1:9000",
        MINIO_PUBLIC_ENDPOINT="",
        MINIO_ACCESS_KEY="mirra_minio",
        MINIO_SECRET_KEY="mirra_minio_dev",
        MINIO_SECURE="false",
        PHOTO_MODERATION="off",
        RATE_LIMIT_PER_MINUTE="0",
        PORT=str(port),
    )


async def truncate_core() -> None:
    """The seed adds only to empty tables, so every table of schema `core` starts empty."""
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        tables = await connection.fetch(
            "SELECT format('%I.%I', schemaname, tablename) AS name FROM pg_tables "
            "WHERE schemaname = 'core' AND tablename <> 'alembic_version'"
        )
        if tables:
            await connection.execute(f"TRUNCATE {', '.join(t['name'] for t in tables)} CASCADE")
    finally:
        await connection.close()


async def apply_special_rows(report: Report, changes: list[SpecialRows]) -> None:
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        for change in changes:
            done = await connection.execute(change.statement, list(change.ids))
            report.require(
                f"{change.name}: {len(change.ids)} rows set as in the fixtures",
                bool(change.ids) and done == f"UPDATE {len(change.ids)}",
                f"{done} for {len(change.ids)} ids",
            )
    finally:
        await connection.close()


async def level_other_stock(report: Report, fixtures_dir: Path = FIXTURES_DIR) -> None:
    """The seed archive holds many more variants than the fixtures keep, 145 of them at or
    below the low-stock threshold: those outside the fixtures get plenty of stock, so both
    cores list the same low SKUs (CON-20)."""
    products = _load(fixtures_dir, "catalog.json")["products"]
    kept = [v["id"] for p in products for v in p["variants"]]
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        done = await connection.execute(
            "UPDATE core.product_variants SET stock = 100 WHERE NOT (id = ANY($1::uuid[]))", kept
        )
    finally:
        await connection.close()
    report.check(f"variants outside the fixtures stocked up ({done})", done.startswith("UPDATE "))


async def add_fixture_users(report: Report, password: str) -> None:
    """The fixture users, verified, with `password`, and the lines of their carts."""
    import argon2  # core_api's dependency: this script runs on core's interpreter

    password_hash = argon2.PasswordHasher().hash(password)  # what core's PasswordHasher checks
    users, lines = fixture_users(), fixture_cart_lines()
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        async with connection.transaction():
            await connection.executemany(
                "INSERT INTO core.users (id, email, password_hash, full_name, phone, role, "
                "status, email_verified_at) VALUES ($1, $2, $3, $4, $5, $6, 'ACTIVE', now())",
                [(u.id, u.email, password_hash, u.full_name, u.phone, u.role) for u in users],
            )
            await connection.executemany(
                "INSERT INTO core.cart_items (user_id, variant_id, quantity) VALUES ($1, $2, $3)",
                lines,
            )
        added = await connection.fetchval(
            "SELECT count(*) FROM core.cart_items WHERE user_id = ANY($1::uuid[])",
            [u.id for u in users],
        )
    finally:
        await connection.close()
    report.require(
        f"{len(users)} fixture users and {len(lines)} cart lines added",
        added == len(lines),
        f"{added} cart lines",
    )


async def _insert_orders(connection: asyncpg.Connection, orders: list[dict]) -> None:
    """Rows of core.orders, order_items, order_status_history and payments for `orders`, in one
    transaction; stock and the inventory ledger are left alone (plan c5 section 6)."""
    rows = [_order_rows(o) for o in orders]
    async with connection.transaction():
        await connection.executemany(
            "INSERT INTO core.orders (id, created_at, code, user_id, guest_email, "
            "guest_token_hash, receiver_name, receiver_phone, ward_code, street, "
            "shipping_fee, status, tracking_no, updated_at) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)",
            [order_row for order_row, *_ in rows],
        )
        await connection.executemany(
            "INSERT INTO core.order_items (order_id, variant_id, product_name, color, size, "
            "unit_price, quantity) VALUES ($1, $2, $3, $4, $5, $6, $7)",
            [item for _, items, *_ in rows for item in items],
        )
        await connection.executemany(
            "INSERT INTO core.order_status_history (order_id, created_at, status, actor_id, "
            "note) VALUES ($1, $2, $3, $4, $5)",
            [row for *_, history, _ in rows for row in history],
        )
        await connection.executemany(
            "INSERT INTO core.payments (id, order_id, method, status, amount, gateway_ref, "
            "txn_id, paid_at, refund_txn_ref, refunded_at) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
            [payment for *_, payment in rows],
        )


async def add_fixture_orders(report: Report) -> None:
    """The fixture orders (orders, lines, status history, payment) by SQL, as placed in the past.
    Idempotent: an order whose code is already there is skipped."""
    orders = fixture_orders()
    codes = [o["code"] for o in orders]
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        present = {
            row["code"]
            for row in await connection.fetch(
                "SELECT code FROM core.orders WHERE code = ANY($1::text[])", codes
            )
        }
        added = [o for o in orders if o["code"] not in present]
        await _insert_orders(connection, added)
        stored = await connection.fetchval(
            "SELECT count(*) FROM core.orders WHERE code = ANY($1::text[])", codes
        )
    finally:
        await connection.close()
    report.require(
        f"{len(added)} fixture orders added, {len(present)} already there",
        stored == len(orders),
        f"{stored} of {len(orders)} fixture orders in core.orders",
    )


async def add_mutable_orders(report: Report) -> None:
    """The orders the staff contract cases move through B6 3-3-1 (roadmap C7, CON-19): put back
    into their fixture state on every run, so the cases find them where they expect them."""
    orders = mutable_fixture_orders()
    codes = [o["code"] for o in orders]
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        async with connection.transaction():
            # Lines and history go with the order (ON DELETE CASCADE); payments restrict.
            await connection.execute(
                "DELETE FROM core.payments WHERE order_id IN "
                "(SELECT id FROM core.orders WHERE code = ANY($1::text[]))",
                codes,
            )
            await connection.execute(
                "DELETE FROM core.inventory_ledger WHERE order_id IN "
                "(SELECT id FROM core.orders WHERE code = ANY($1::text[]))",
                codes,
            )
            await connection.execute("DELETE FROM core.orders WHERE code = ANY($1::text[])", codes)
        await _insert_orders(connection, orders)
        stored = await connection.fetchval(
            "SELECT count(*) FROM core.orders WHERE code = ANY($1::text[])", codes
        )
    finally:
        await connection.close()
    report.require(
        f"{len(orders)} mutable fixture orders reset for the staff cases",
        stored == len(orders),
        f"{stored} of {len(orders)} in core.orders",
    )


def prepare(
    report: Report,
    port: int,
    ai_port: int,
    env: dict[str, str],
    ai_environment: dict[str, str],
    password: str,
) -> None:
    for path in (interpreter(CORE_DIR), interpreter(AI_DIR)):
        report.require(f"{path} exists", path.is_file(), "run `uv sync` in that service")
    report.require(f"{PRIVATE_KEY} exists", PRIVATE_KEY.is_file(), "run scripts/dev_keys.py")
    report.require(f"port {port} is free", not port_in_use(port), "choose another with --port")
    report.require(
        f"port {ai_port} is free", not port_in_use(ai_port), "choose another with --ai-port"
    )
    migrate(report, "core_api", CORE_DIR, env)
    migrate(report, "ai_service", AI_DIR, ai_environment)
    asyncio.run(truncate_core())
    with redis.Redis.from_url(REDIS_URL) as queue:
        queue.flushdb()
    report.check("throwaway data reset (schema core, Redis database 13)", True)
    seeded = run_command(
        CORE_DIR,
        ["-m", "core_api.workers", "seed", "--zip", str(SEED_ZIP)],
        env,
        timeout=SEED_TIMEOUT_SECONDS,
    )
    report.require("the seed archive is loaded", seeded.returncode == 0, seeded.stdout[-3000:])
    asyncio.run(apply_special_rows(report, special_rows()))
    asyncio.run(level_other_stock(report))
    asyncio.run(add_fixture_users(report, password))
    asyncio.run(add_fixture_orders(report))
    asyncio.run(add_mutable_orders(report))


# --------------------------------------------------------------------------- run


def run_contract_tests(
    report: Report, url: str, ai_url: str, service_key: str, password: str, run_dir: Path
) -> None:
    junit_xml = run_dir / "contract.xml"
    result = subprocess.run(
        [
            str(interpreter(AI_DIR)),
            *("-m", "pytest", "tests/contract", "-m", "contract", "-q"),
            *("-p", "no:cacheprovider", f"--junitxml={junit_xml}"),
        ],
        cwd=AI_DIR,
        env=child_env(
            CONTRACT_CORE_URL=url,
            CONTRACT_SERVICE_KEY=service_key,
            CONTRACT_AI_URL=ai_url,  # CON-26 asks ai's usage API directly too
            CONTRACT_REDIS_URL=REDIS_URL,  # CON-25 reads core's settings stream
            **{PASSWORD_VAR: password},
        ),
        timeout=600,
        check=False,
    )
    report.check("pytest -m contract passes", result.returncode == 0, f"exit {result.returncode}")
    real = passed_real_cases(junit_xml) if junit_xml.is_file() else 0
    report.check(f"cases passed against the real core: {real}", real > 0, "none ran")


def execute(
    report: Report, port: int, ai_port: int, run_dir: Path, services: list[Service]
) -> None:
    """Appends to `services` what it starts, so the caller can stop them whatever happens."""
    service_key = secrets.token_urlsafe(32)
    password = secrets.token_urlsafe(18)  # of the fixture users, for this run only
    url, ai_url = f"http://127.0.0.1:{port}", f"http://127.0.0.1:{ai_port}"
    env = core_env(service_key, ai_url)
    ai_environment = ai_env(service_key, url, ai_port)
    prepare(report, port, ai_port, env, ai_environment, password)
    command = [
        *("-m", "uvicorn", "core_api.main:create_app", "--factory"),
        *("--host", "127.0.0.1", "--port", str(port)),
    ]
    planned = [
        Service("core-api", CORE_DIR, command, env, run_dir),
        Service("ai-service", AI_DIR, ["-m", "ai_service.eval.dev_app"], ai_environment, run_dir),
    ]
    with httpx.Client(trust_env=False) as client:
        for service, health in zip(planned, (url, ai_url), strict=True):
            services.append(service)
            service.start()
            problem = wait_healthy(client, service, f"{health}/health")
            report.require(f"{service.name} is healthy on {health}", not problem, problem)
    run_contract_tests(report, url, ai_url, service_key, password, run_dir)
    check_services(report, services)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="for core-api")
    parser.add_argument("--ai-port", type=int, default=DEFAULT_AI_PORT, help="for ai-service")
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="parent folder for logs and the report; kept after the run (default: temporary)",
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="mirra-contract-", dir=args.work_dir))

    report = Report()
    services: list[Service] = []
    try:
        execute(report, args.port, args.ai_port, run_dir, services)
    except Abort:
        print("Stopped: later checks depend on the failed one.")
    except (
        OSError,
        KeyError,
        ValueError,
        httpx.HTTPError,
        redis.RedisError,
        asyncpg.PostgresError,
        subprocess.SubprocessError,
        ElementTree.ParseError,
    ):
        # Reported as a failed check; anything else ends the run with its own traceback.
        report.check("the run completed", False, traceback.format_exc())
    finally:
        for service in services:
            service.stop()
        if services:
            released = wait_until(lambda: not port_in_use(args.port), 15)
            report.check("core-api is stopped, its port is free", released, args.port)

    print(f"\n{report.passed} passed, {report.failed} failed")
    if report.failed or args.work_dir:
        print(f"Logs and report: {run_dir}")
    else:
        shutil.rmtree(run_dir)
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
