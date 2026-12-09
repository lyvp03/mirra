#!/usr/bin/env python3
"""End-to-end check of the catalog (roadmap C8 exit; test E2E of docs/plans/c8-products-prices.md).

Starts core-api, core-worker, ai_service's dev app and its dev worker (the index consumer) with
their own virtualenv interpreters, on free ports (default 8010 and 8011, beside a dev stack on
8000/8001). As an Admin it creates a product, two variants and a photo, prices and publishes it,
then waits for ai_service's search index (`ai.search_documents`) to hold the name (< 60 s),
renames it and waits for the new name (< 60 s), and hides it: the public `/products?ids=` stops
listing it at once. Finally it deletes the product, which removes its photo from the store.

Needs `docker compose up -d` (Postgres, Redis, MinIO), `uv sync` in both services and the dev
key pair (scripts/dev_keys.py: core signs the tokens, ai_service reads core's JWKS). Throwaway
data only: Postgres database `mirra_test` (every table of schema `core` is TRUNCATED; one
category, an Admin and a customer are inserted by SQL with a password made for this run) and
Redis database 13 (FLUSHED). The photo goes to the dev MinIO bucket `products` and is deleted
with the product. Paid and remote providers are blanked (no LLM, embedding, try-on, payment,
mail, backup or tracing keys): embeddings come from ai_service's lexical fake, so nothing leaves
this machine. Do not run it beside scripts/e2e_identity.py, scripts/contract_core.py,
scripts/e2e_settings.py or core_api's tests, which use the same database.

Run from the repo root:
    uv run --offline --no-sync --project core_api python scripts/e2e_catalog.py
Options: --port (default 8010), --ai-port (8011), --work-dir DIR (keeps the logs).

Prints one line per check; exits 1 if any check fails. Service logs of a failed run are kept,
in the folder printed at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import asyncpg
import httpx
import redis
from contract_core import truncate_core
from e2e_identity import (
    AI_DATABASE_URL,
    AI_DIR,
    CORE_DATABASE_URL,
    CORE_DIR,
    PRIVATE_KEY,
    REDIS_URL,
    WEB_URL,
    Abort,
    Report,
    Service,
    bearer,
    check_services,
    child_env,
    interpreter,
    migrate,
    port_in_use,
    wait_healthy,
    wait_until,
)

DEFAULT_PORT = 8010  # not 8000: a dev core may be running there
DEFAULT_AI_PORT = 8011
API = "/api/v1"
AI_API = "/ai/v1"
INDEX_SECONDS = 60  # roadmap C8: "in the index within a minute"
CATEGORY = (
    "ao-thun-croptop",
    "Áo thun",
    "TOP",
)  # slug, name, slot; known weight (plan c8 D10)
COLOUR = "Kem"

# Text settings of paid or remote services that OFFLINE (e2e_identity) leaves alone; environment
# variables win over the services' .env files.
CORE_BLANKS = {
    "PAYOS_CLIENT_ID": "",
    "PAYOS_API_KEY": "",
    "PAYOS_CHECKSUM_KEY": "",
    "SMTP_HOST": "",
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "BACKUP_DATABASE_URL": "",
    "BACKUP_S3_ENDPOINT": "",
    "BACKUP_S3_ACCESS_KEY": "",
    "BACKUP_S3_SECRET_KEY": "",
    "ADMIN_EMAIL": "",
    "ADMIN_PASSWORD": "",
}
AI_BLANKS = {
    "TRYON_PROVIDER": "",
    "FASHN_API_KEY": "",
    "FASHN_WEBHOOK_SECRET": "",
    "REALTIME_PROVIDER": "",
    "DECART_API_KEY": "",
}
MINIO = {
    "MINIO_ENDPOINT": "127.0.0.1:9000",
    "MINIO_PUBLIC_ENDPOINT": "",
    "MINIO_ACCESS_KEY": "mirra_minio",
    "MINIO_SECRET_KEY": "mirra_minio_dev",
    "MINIO_SECURE": "false",
}


def describe(response: httpx.Response) -> str:
    return f"HTTP {response.status_code} {response.text[:300]}"


def body_of(response: httpx.Response, status: int = 200) -> dict:
    """The JSON object of an answer with `status`, else empty."""
    if response.status_code != status:
        return {}
    body = response.json()
    return body if isinstance(body, dict) else {}


def elapsed_until(condition: Callable[[], bool], timeout: float, interval: float = 0.5):
    """Seconds until `condition` held, or None if it did not within `timeout`."""
    start = time.monotonic()
    while True:
        if condition():
            return time.monotonic() - start
        if time.monotonic() - start >= timeout:
            return None
        time.sleep(interval)


# --------------------------------------------------------------------------- the stack


@dataclass(frozen=True)
class Account:
    id: str
    email: str
    role: str


@dataclass(frozen=True)
class Stack:
    """The running services of one run and the accounts made for it."""

    core: str  # root URL of core-api
    ai: str  # root URL of ai_service
    service_key: str
    password: str  # of every account below, for this run only
    admin: Account
    customer: Account


def core_env(service_key: str, ai_url: str, outbox: Path) -> dict[str, str]:
    return child_env(
        DATABASE_URL=CORE_DATABASE_URL,
        INTERNAL_SERVICE_KEY=service_key,
        AI_SERVICE_URL=ai_url,  # the report asks ai for its usage (plan c9 D19)
        AI_SERVICE_KEY=service_key,
        JWT_PRIVATE_KEY_PATH=str(PRIVATE_KEY),
        JWT_PREVIOUS_PUBLIC_KEY_PATHS="[]",
        PUBLIC_WEB_URL=WEB_URL,
        RATE_LIMIT_PER_MINUTE="0",  # limits are core's own tests; the checks poll
        PAYMENT_GATEWAY="fake",  # ADR 0026 D1
        EMAIL_OUTBOX_DIR=str(outbox),
        **MINIO,
        **CORE_BLANKS,
    )


def ai_env(service_key: str, core_url: str, ai_url: str, port: int) -> dict[str, str]:
    """The dev app and dev worker on the real core of this run. With the LLM and embedding keys
    blank (OFFLINE) the worker embeds with the lexical fake and the chat model is never built."""
    return child_env(
        DATABASE_URL=AI_DATABASE_URL,
        REDIS_URL=REDIS_URL,
        JWKS_URL=f"{core_url}{API}/.well-known/jwks.json",
        JWT_ISSUER="mirra-core",
        JWT_AUDIENCE="mirra-ai",
        CORE_API_BASE_URL=core_url,
        CORE_SERVICE_KEY=service_key,
        INTERNAL_SERVICE_KEY=service_key,
        PUBLIC_BASE_URL=ai_url,
        PHOTO_MODERATION="off",
        RATE_LIMIT_PER_MINUTE="0",
        PORT=str(port),
        **MINIO,
        **AI_BLANKS,
    )


async def add_fixtures(password: str) -> tuple[Account, Account]:
    """One category, a verified Admin and a verified customer, by SQL as contract_core.py adds
    its users: never `core_api.workers create-admin`, never the dev database."""
    import argon2  # core_api's dependency: this script runs on core's interpreter

    password_hash = argon2.PasswordHasher().hash(password)  # what core's PasswordHasher checks
    tag = secrets.token_hex(4)
    admin = Account(str(uuid.uuid4()), f"e2e-admin-{tag}@example.com", "ADMIN")
    customer = Account(str(uuid.uuid4()), f"e2e-customer-{tag}@example.com", "CUSTOMER")
    connection = await asyncpg.connect(CORE_DATABASE_URL.replace("+asyncpg", ""))
    try:
        async with connection.transaction():
            await connection.execute(
                "INSERT INTO core.categories (name, slug, slot) VALUES ($1, $2, $3)",
                CATEGORY[1],
                CATEGORY[0],
                CATEGORY[2],
            )
            await connection.executemany(
                "INSERT INTO core.users (id, email, password_hash, full_name, phone, role, "
                "status, email_verified_at) VALUES ($1, $2, $3, $4, NULL, $5, 'ACTIVE', now())",
                [
                    (a.id, a.email, password_hash, f"E2E {a.role.title()}", a.role)
                    for a in (admin, customer)
                ],
            )
    finally:
        await connection.close()
    return admin, customer


def prepare(
    report: Report,
    ports: tuple[int, int],
    env: dict[str, str],
    ai_environment: dict[str, str],
    password: str,
) -> tuple[Account, Account]:
    for path in (interpreter(CORE_DIR), interpreter(AI_DIR)):
        report.require(f"{path} exists", path.is_file(), "run `uv sync` in that service")
    report.require(f"{PRIVATE_KEY} exists", PRIVATE_KEY.is_file(), "run scripts/dev_keys.py")
    for port, flag in zip(ports, ("--port", "--ai-port"), strict=True):
        report.require(f"port {port} is free", not port_in_use(port), f"choose another with {flag}")
    migrate(report, "core_api", CORE_DIR, env)
    migrate(report, "ai_service", AI_DIR, ai_environment)
    asyncio.run(truncate_core())
    with redis.Redis.from_url(REDIS_URL) as queue:
        queue.flushdb()
    report.check("throwaway data reset (schema core, Redis database 13)", True)
    admin, customer = asyncio.run(add_fixtures(password))
    report.check(f"category {CATEGORY[0]}, an Admin and a customer added", True)
    return admin, customer


def start_services(
    report: Report,
    client: httpx.Client,
    planned: list[tuple[Service, str | None]],
    services: list[Service],
) -> None:
    """Start each service, appending it to `services` first, so the caller stops it whatever
    happens; an API must answer its health check, a worker must still run after 5 s."""
    for service, _ in planned:
        services.append(service)
        service.start()
    for service, health in planned:
        if health is not None:
            problem = wait_healthy(client, service, f"{health}/health")
            report.require(f"{service.name} is healthy on {health}", not problem, problem)
    for service, health in planned:
        if health is None:
            died = wait_until(lambda s=service: not s.alive(), 5)
            report.require(f"{service.name} is running", not died, service.log_text()[-3000:])


def execute(
    report: Report,
    ports: tuple[int, int],
    run_dir: Path,
    services: list[Service],
    checks: Callable[[Report, Stack, httpx.Client], None],
) -> None:
    """Prepares the data, starts the four processes and runs `checks` against them."""
    service_key = secrets.token_urlsafe(32)  # one throwaway key serves both directions
    password = secrets.token_urlsafe(18)
    core_url, ai_url = (f"http://127.0.0.1:{port}" for port in ports)
    outbox = run_dir / "outbox"
    outbox.mkdir()
    env = core_env(service_key, ai_url, outbox)
    ai_environment = ai_env(service_key, core_url, ai_url, ports[1])
    admin, customer = prepare(report, ports, env, ai_environment, password)
    core_api = [
        *("-m", "uvicorn", "core_api.main:create_app", "--factory"),
        *("--host", "127.0.0.1", "--port", str(ports[0])),
    ]
    planned: list[tuple[Service, str | None]] = [
        (Service("core-api", CORE_DIR, core_api, env, run_dir), core_url),
        (
            Service("core-worker", CORE_DIR, ["-m", "core_api.workers"], env, run_dir),
            None,
        ),
        (
            Service(
                "ai-service",
                AI_DIR,
                ["-m", "ai_service.eval.dev_app"],
                ai_environment,
                run_dir,
            ),
            ai_url,
        ),
        (
            Service(
                "ai-worker",
                AI_DIR,
                ["-m", "ai_service.eval.dev_worker"],
                ai_environment,
                run_dir,
            ),
            None,
        ),
    ]
    with httpx.Client(timeout=30, trust_env=False) as client:
        start_services(report, client, planned, services)
        checks(
            report,
            Stack(core_url, ai_url, service_key, password, admin, customer),
            client,
        )
    check_services(report, services)


def sign_in(report: Report, client: httpx.Client, stack: Stack, account: Account) -> str:
    """The access token of `account`; aborts without one."""
    client.cookies.clear()  # the refresh cookie is not used here
    response = client.post(
        f"{stack.core}{API}/auth/login",
        json={"email": account.email, "password": stack.password},
    )
    client.cookies.clear()
    token = body_of(response).get("access_token")
    report.require(f"the {account.role.lower()} signs in", bool(token), describe(response))
    return token


def run(
    argv: list[str] | None,
    description: str | None,
    prefix: str,
    checks: Callable[[Report, Stack, httpx.Client], None],
) -> int:
    """Shared `main` of the E2E scripts built on this stack."""
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="for core-api")
    parser.add_argument("--ai-port", type=int, default=DEFAULT_AI_PORT, help="for ai-service")
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="parent folder for logs; kept after the run (default: temporary)",
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=args.work_dir))
    ports = (args.port, args.ai_port)

    report = Report()
    services: list[Service] = []
    try:
        execute(report, ports, run_dir, services, checks)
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
    ):
        # Reported as a failed check; anything else ends the run with its own traceback.
        report.check("the run completed", False, traceback.format_exc())
    finally:
        for service in reversed(services):
            service.stop()
        if services:
            released = wait_until(lambda: not any(map(port_in_use, ports)), 15)
            report.check("every started process is stopped, ports are free", released, ports)

    print(f"\n{report.passed} passed, {report.failed} failed")
    if report.failed or args.work_dir:
        print(f"Logs: {run_dir}")
    else:
        shutil.rmtree(run_dir)
    return 1 if report.failed else 0


# --------------------------------------------------------------------------- catalog helpers


def photo(width: int = 480, height: int = 600) -> bytes:
    """A 4:5 PNG at the minimum size (plan c8 D9), as core's tests make one."""
    from PIL import Image  # core_api's dependency (pillow)

    out = io.BytesIO()
    Image.new("RGB", (width, height), (180, 140, 120)).save(out, "PNG")
    return out.getvalue()


async def _index_row(product_id: str) -> asyncpg.Record | None:
    connection = await asyncpg.connect(AI_DATABASE_URL.replace("+asyncpg", ""))
    try:
        return await connection.fetchrow(
            "SELECT content, visible FROM ai.search_documents "
            "WHERE source_type = 'PRODUCT' AND source_id = $1",
            uuid.UUID(product_id),
        )
    finally:
        await connection.close()


def index_row(product_id: str) -> asyncpg.Record | None:
    return asyncio.run(_index_row(product_id))


def first_line(row: asyncpg.Record | None) -> str | None:
    """The name line of an indexed product (`name` or `name / name_vi`, domain.search)."""
    return None if row is None else row["content"].splitlines()[0]


@dataclass
class Catalog:
    report: Report
    client: httpx.Client
    stack: Stack
    token: str
    product_id: str = ""  # of the product this run creates

    def admin(self, method: str, path: str, **kwargs) -> httpx.Response:
        return self.client.request(
            method,
            f"{self.stack.core}{API}/admin{path}",
            headers=bearer(self.token),
            **kwargs,
        )

    def public_ids(self, product_id: str) -> list[dict]:
        """Items of the public `/products?ids=` for this product; aborts on another status."""
        response = self.client.get(f"{self.stack.core}{API}/products", params={"ids": product_id})
        self.report.require(
            "public /products?ids= answers 200",
            response.status_code == 200,
            describe(response),
        )
        return response.json()["items"]

    def wait_index(self, name: str, condition: Callable[[asyncpg.Record | None], bool]) -> None:
        """Checks that the index row reaches `condition` within INDEX_SECONDS."""
        last: list[asyncpg.Record | None] = [None]

        def reached() -> bool:
            last[0] = index_row(self.product_id)
            return condition(last[0])

        took = elapsed_until(reached, INDEX_SECONDS)
        row = last[0]
        self.report.check(
            f"{name} after {took:.1f} s (< {INDEX_SECONDS} s)" if took is not None else name,
            took is not None,
            f"not within {INDEX_SECONDS} s; last row: "
            f"{None if row is None else dict(row) | {'content': row['content'][:200]}}",
        )


# --------------------------------------------------------------------------- the checks


def create_product(catalog: Catalog, name: str) -> dict:
    """A hidden product with two variants of one colour and a flat-lay photo of that colour."""
    report = catalog.report
    response = catalog.admin(
        "POST",
        "/products",
        json={
            "name": name,
            "category": CATEGORY[0],
            "description": "Áo croptop vải lụa, tạo bởi kiểm thử đầu cuối.",
            "material": "Lụa",
        },
    )
    product = body_of(response, 201)
    report.require(
        "Admin POST /admin/products: 201, HIDDEN, slug from the name",
        product.get("status") == "HIDDEN" and bool(product.get("slug")),
        describe(response),
    )
    catalog.product_id = product["id"]
    for size in ("S", "M"):
        # Stock 0: no ledger row, so the product can be deleted at the end (plan c8 D5).
        response = catalog.admin(
            "POST",
            f"/products/{product['id']}/variants",
            json={"color": COLOUR, "size": size},
        )
        variant = body_of(response, 201)
        report.require(
            f"POST variant {COLOUR}/{size}: 201 with a generated SKU",
            bool(variant.get("sku")),
            describe(response),
        )
    response = catalog.admin(
        "POST",
        f"/products/{product['id']}/images",
        data={"kind": "FLAT_LAY", "color": COLOUR},
        files={"file": ("e2e.png", photo(), "image/png")},
    )
    image = body_of(response, 201)
    report.require("POST a 480x600 photo: 201", bool(image.get("url")), describe(response))
    served = catalog.client.get(image["url"])
    report.check(
        "the photo is served from the store as WebP",
        served.status_code == 200 and served.headers.get("content-type") == "image/webp",
        f"HTTP {served.status_code} {served.headers.get('content-type')}",
    )
    report.check(
        "before publishing, public /products?ids= does not list it",
        catalog.public_ids(product["id"]) == [],
        "listed while hidden",
    )
    return product


def publish(catalog: Catalog, name: str) -> None:
    report = catalog.report
    response = catalog.admin(
        "PUT",
        f"/products/{catalog.product_id}/price",
        json={"price": 350_000, "publish": True},
    )
    product = body_of(response)
    report.require(
        "Admin PUT /price with publish: 200, PUBLISHED at 350,000",
        product.get("status") == "PUBLISHED" and product.get("price") == 350_000,
        describe(response),
    )
    items = catalog.public_ids(catalog.product_id)
    report.check(
        "public /products?ids= lists it at once",
        [i["name"] for i in items] == [name],
        items,
    )
    catalog.wait_index(
        "ai.search_documents has the name, visible",
        lambda row: first_line(row) == name and row["visible"] is True,
    )


def rename(catalog: Catalog, old: str, new: str) -> None:
    report = catalog.report
    response = catalog.admin("PATCH", f"/products/{catalog.product_id}", json={"name": new})
    report.require("PATCH the name: 200", body_of(response).get("name") == new, describe(response))
    items = catalog.public_ids(catalog.product_id)
    report.check(
        "public /products?ids= shows the new name at once",
        [i["name"] for i in items] == [new],
        items,
    )
    catalog.wait_index(
        "ai.search_documents has the new name instead of the old one",
        lambda row: first_line(row) == new and old not in row["content"],
    )


def hide(catalog: Catalog) -> None:
    report = catalog.report
    response = catalog.admin("GET", f"/products/{catalog.product_id}")
    slug = body_of(response).get("slug")
    report.require("GET /admin/products/{id}: 200", bool(slug), describe(response))
    response = catalog.admin("PATCH", f"/products/{catalog.product_id}", json={"status": "HIDDEN"})
    report.require(
        "PATCH status HIDDEN: 200",
        body_of(response).get("status") == "HIDDEN",
        describe(response),
    )
    items = catalog.public_ids(catalog.product_id)
    report.check("public /products?ids= returns it no more, at once", items == [], items)
    report.response(
        "public /products/{slug} answers 404 at once",
        catalog.client.get(f"{catalog.stack.core}{API}/products/{slug}"),
        404,
        "NOT_FOUND",
    )
    catalog.wait_index(
        "ai.search_documents marks it not visible",
        lambda row: row is not None and row["visible"] is False,
    )


def delete(catalog: Catalog) -> None:
    """Clean-up: the product and its photo go; the index drops the document."""
    report = catalog.report
    report.response(
        "DELETE /admin/products/{id} (clean-up, the photo leaves the store): 204",
        catalog.admin("DELETE", f"/products/{catalog.product_id}"),
        204,
    )
    catalog.wait_index("ai.search_documents drops the deleted product", lambda row: row is None)


def check_catalog(report: Report, stack: Stack, client: httpx.Client) -> None:
    token = sign_in(report, client, stack, stack.admin)
    catalog = Catalog(report, client, stack, token)
    tag = secrets.token_hex(3)
    old, new = f"Áo croptop E2E {tag}", f"Áo lụa E2E {tag}"
    create_product(catalog, old)
    publish(catalog, old)
    rename(catalog, old, new)
    hide(catalog)
    delete(catalog)


def main(argv: list[str] | None = None) -> int:
    return run(argv, __doc__, "mirra-e2e-catalog-", check_catalog)


if __name__ == "__main__":
    sys.exit(main())
